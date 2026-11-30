"""Weekly copy of QA's database outside Railway: the newest hourly pg_dump (the db-backup cron service,
tools/backup/hourly_dump.sh) downloaded from the private db-backups bucket to a local folder.

    python tools/backup/fetch_qa_backup.py [--out DIR] [--keep 8]

DIR defaults to qa-backups/ at the repository root (git-ignored; in the OneDrive folder, so it has a second
copy off this machine too). Each run writes DIR/YYYY-MM-DD/ with the .dump, its .sha256 and .counts (rows per
table), checks the checksum and that pg_dump's table count is there, and keeps the newest --keep dated folders.

The bucket's credentials are read from Railway's API each time (bucketS3Credentials) with the workspace token in
the secrets folder (tools/secrets/config.py: BhojanGo_Railway_Tokens.txt, "Railway_Account_Token"), so no
credential is stored anywhere new. Prints keys, sizes and counts only, never a credential or a row.
Run weekly by the Windows scheduled task "BhojanGo QA weekly backup" (docs/runbooks/railway-deploy.md).
Needs boto3. Exit 0 on success, 1 on a failed or stale backup.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "secrets"))
import config  # noqa: E402

PROJECT = "a478c3bb-05df-4b12-935a-905544c64362"   # BhojanGo
ENVIRONMENT = "865f9c64-9286-4100-a3e7-e38a8f4e7007"  # QA
BUCKET_NAME = "db-backups"
MAX_AGE_H = 26  # a weekly copy of a dump older than a day means the hourly job stopped: say so


def account_token() -> str:
    f = config.secrets_dir() / "BhojanGo_Railway_Tokens.txt"
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.lower().startswith("railway_account_token"):
            return re.sub(r"\s", "", line.split(":", 1)[1])
    raise SystemExit(f"no Railway_Account_Token line in {f.name}")


def gql(query: str) -> dict:
    req = urllib.request.Request("https://backboard.railway.com/graphql/v2", data=json.dumps({"query": query}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {account_token()}",
                                          "User-Agent": "bhojango-qa-backup/1"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit(f"Railway API: {body['errors'][0].get('message')}")
    return body["data"]


def s3_client():  # type: ignore[no-untyped-def]
    import boto3
    from botocore.config import Config

    buckets = gql(f'query {{ project(id: "{PROJECT}") {{ buckets {{ edges {{ node {{ id name }} }} }} }} }}')
    bid = next(e["node"]["id"] for e in buckets["project"]["buckets"]["edges"] if e["node"]["name"] == BUCKET_NAME)
    c = gql(f'query {{ bucketS3Credentials(bucketId: "{bid}", environmentId: "{ENVIRONMENT}", projectId: "{PROJECT}") '
            "{ accessKeyId secretAccessKey endpoint bucketName region urlStyle } }")["bucketS3Credentials"]
    c = c[0] if isinstance(c, list) else c
    style = "virtual" if str(c.get("urlStyle", "")).startswith("virtual") else "path"
    s3 = boto3.client("s3", endpoint_url=c["endpoint"], aws_access_key_id=c["accessKeyId"],
                      aws_secret_access_key=c["secretAccessKey"], region_name=c["region"] or "auto",
                      config=Config(s3={"addressing_style": style}))
    return s3, c["bucketName"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "qa-backups"))
    ap.add_argument("--keep", type=int, default=8)
    a = ap.parse_args()
    s3, bucket = s3_client()
    latest = json.loads(s3.get_object(Bucket=bucket, Key="qa/latest.json")["Body"].read())
    taken = datetime.strptime(latest["taken_at"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    out = Path(a.out) / datetime.now(UTC).strftime("%Y-%m-%d")
    out.mkdir(parents=True, exist_ok=True)
    name = latest["key"].rsplit("/", 1)[1]
    for suffix in ("", ".sha256", ".counts"):
        s3.download_file(bucket, latest["key"] + suffix, str(out / (name + suffix)))
    dump = out / name
    sha = hashlib.sha256(dump.read_bytes()).hexdigest()
    want = (out / (name + ".sha256")).read_text().strip()
    rows = len((out / (name + ".counts")).read_text().splitlines())
    print(f"{dump} {dump.stat().st_size} bytes, {latest['tables']} tables, {rows} table counts, taken {latest['taken_at']}")
    problems = []
    if sha != want or sha != latest["sha256"]:
        problems.append("checksum mismatch")
    age_h = (datetime.now(UTC) - taken).total_seconds() / 3600
    if age_h > MAX_AGE_H:
        problems.append(f"the newest dump is {age_h:.0f} h old: the hourly job stopped")
    dated = sorted(p for p in Path(a.out).iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name))
    for old in dated[:-a.keep] if a.keep > 0 else []:
        shutil.rmtree(old)
        print(f"removed {old.name} (keeping the newest {a.keep})")
    if problems:
        print("FAILED: " + "; ".join(problems))
        return 1
    print(f"OK: sha256 verified; {age_h:.1f} h old")
    return 0


if __name__ == "__main__":
    sys.exit(main())
