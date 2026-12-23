#!/usr/bin/env bash
# R60: the QA screen fixtures' key and a proof that the endpoint works (docs/qa-screen-links.md), through SSM Run
# Command on the QA server only. Nothing secret is printed: the key is made on the server, kept in SSM and the env
# files, and the proof prints HTTP status codes only (never a token or the key).
#   key     make /bhojango/qa/secret/shared/QA_FIXTURE_KEY if it is missing (the server's own role may create a
#           secret, never overwrite one; files/deploy.sh then loads it into both countries' env files). Run before
#           the release, so the deploy that follows picks it up.
#   proof   in each country's core-api container (the key never leaves it): GET /qa/fixtures without a key (401),
#           POST /qa/fixtures/customer-signed-in (201), DELETE it (200), DELETE it again (404).
#   handback  the key encrypted (RSA-OAEP SHA-256) to the one-time public key in PUBLIC_KEY_B64 (base64 of a PEM), as
#           infra.yml's qa-razorpay-webhook-secret: only the holder of the private key can read it (to store it as the
#           GitHub secret QA_FIXTURE_KEY for the screen pipeline). Prints the ciphertext only.
#   usage: qa-fixtures.sh key|proof|handback
set -euo pipefail
MODE="${1:-}"
REGION=us-west-2
case "$MODE" in key | proof | handback) ;; *) echo "usage: qa-fixtures.sh key|proof|handback"; exit 1 ;; esac
if [ "$MODE" = handback ]; then
  [[ "${PUBLIC_KEY_B64:-}" =~ ^[A-Za-z0-9+/=]+$ ]] || { echo "::error::PUBLIC_KEY_B64 (base64 of a PEM public key) is required"; exit 1; }
fi
ID=$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=tag:deploy-target,Values=qa Name=instance-state-name,Values=running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" != None ] && [ -n "$ID" ] || { echo "::error::no running QA server"; exit 1; }

read -r -d '' KEY_SCRIPT <<'SCRIPT' || true
set -euo pipefail
grep -qE "^ENV='?qa'?$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
# shellcheck source=/dev/null
source /opt/bhojango/server.conf
name="$PREFIX/secret/shared/QA_FIXTURE_KEY"
if [ -n "$(aws ssm get-parameter --region "$REGION" --name "$name" --query Parameter.Name --output text 2>/dev/null || true)" ]; then
  echo "QA_FIXTURE_KEY: already there"
else
  umask 077
  tmp=$(mktemp)
  openssl rand -base64 48 | tr -d '\n=+/' > "$tmp"
  aws ssm put-parameter --region "$REGION" --name "$name" --type SecureString --value "file://$tmp" >/dev/null
  rm -f "$tmp"
  echo "QA_FIXTURE_KEY: made (SecureString)"
fi
SCRIPT

read -r -d '' PROOF_SCRIPT <<'SCRIPT' || true
set -euo pipefail
grep -qE "^ENV='?qa'?$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
fail=0
for c in us in; do
  ctr=$(docker ps -q --filter "label=com.docker.compose.service=core-api-$c" | head -1)
  [ -n "$ctr" ] || { echo "$c: core-api-$c is not running"; fail=1; continue; }
  # The script runs inside the container: the key is its own environment variable; only status codes come out.
  docker exec -i -e MARKET="$c" "$ctr" python - <<'PY' || fail=1
import json, os, sys, urllib.error, urllib.request

BASE = "http://localhost:8001/qa/fixtures"
KEY = os.environ.get("QA_FIXTURE_KEY", "")


def call(method, path, key=None, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    if key is not None:
        req.add_header("X-QA-Fixture-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


m = os.environ["MARKET"]
if not KEY:
    print(f"{m}: QA_FIXTURE_KEY is not in this container's environment (deploy after 'key')")
    sys.exit(1)
steps = [("GET /qa/fixtures, no key", call("GET", "")[0], 401),
         ("GET /qa/fixtures, wrong key", call("GET", "", key="wrong")[0], 401)]
code, out = call("POST", "/customer-signed-in", key=KEY, body={"market": m})
steps.append(("POST /qa/fixtures/customer-signed-in", code, 201))
fid = out.get("fixture_id", "0" * 32)
steps.append(("DELETE /qa/fixtures/<id>", call("DELETE", "/" + fid, key=KEY)[0], 200))
steps.append(("DELETE /qa/fixtures/<id> again", call("DELETE", "/" + fid, key=KEY)[0], 404))
for what, got, want in steps:
    print(f"{m}: {what} -> {got} (want {want})")
sys.exit(0 if all(got == want for _, got, want in steps) else 1)
PY
done
exit $fail
SCRIPT

read -r -d '' HANDBACK_SCRIPT <<SCRIPT || true
set -euo pipefail
grep -qE "^ENV='?qa'?\$" /opt/bhojango/server.conf || { echo "not the QA server: refused"; exit 3; }
# shellcheck source=/dev/null
source /opt/bhojango/server.conf
umask 077
T=\$(mktemp -d)
echo "${PUBLIC_KEY_B64:-}" | base64 -d > "\$T/pub.pem"
aws ssm get-parameter --region "\$REGION" --name "\$PREFIX/secret/shared/QA_FIXTURE_KEY" --with-decryption \\
  --query Parameter.Value --output text | tr -d '\n' \\
  | openssl pkeyutl -encrypt -pubin -inkey "\$T/pub.pem" -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 \\
  | base64 -w0 > "\$T/ct"
echo "ENCRYPTED_KEY=\$(cat "\$T/ct")"
rm -rf "\$T"
SCRIPT

case "$MODE" in key) REMOTE="$KEY_SCRIPT" ;; proof) REMOTE="$PROOF_SCRIPT" ;; *) REMOTE="$HANDBACK_SCRIPT" ;; esac
PARAMS=$(jq -n --arg s "$REMOTE" '{commands: [$s]}')
CMD=$(aws ssm send-command --region "$REGION" --instance-ids "$ID" --document-name AWS-RunShellScript \
  --comment "bhojango qa fixtures $MODE" --parameters "$PARAMS" --timeout-seconds 300 --query Command.CommandId --output text)
STATUS=Pending
for _ in $(seq 1 30); do
  sleep 10
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
    --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending | InProgress | Delayed) ;; *) break ;; esac
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD" --instance-id "$ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text | tail -30
echo "qa fixtures $MODE: $STATUS"
[ "$STATUS" = Success ]
