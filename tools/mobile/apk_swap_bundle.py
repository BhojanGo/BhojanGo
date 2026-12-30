"""R61 speed: put a new JavaScript bundle into a cached QA release APK and sign it (test installs only).

    python3 tools/mobile/apk_swap_bundle.py <base.apk> <index.android.bundle> <out.apk>

The base APK is the last full Gradle build of the same native inputs (the workflow's native cache key). Every entry is copied as it
was (stored stays stored: native libraries and resources.arsc must not be compressed), assets/index.android.bundle is replaced, the
old signature is dropped; then zipalign and apksigner (v1-v3) with a throwaway key, as the debug keystore was. Needs the Android SDK
build-tools ($ANDROID_HOME/build-tools/<newest>) and keytool.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BUNDLE = "assets/index.android.bundle"


def tool(name: str) -> str:
    bt = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/usr/local/lib/android/sdk") / "build-tools"
    for d in sorted(bt.iterdir(), key=lambda p: [int(x) if x.isdigit() else 0 for x in p.name.replace("-", ".").split(".")], reverse=True):
        for n in (name, name + ".exe", name + ".bat"):  # R80: Windows build-tools are zipalign.exe and apksigner.bat
            if (d / n).exists():
                return str(d / n)
    raise SystemExit(f"{name} not found under {bt}")


def main() -> None:
    base, bundle, out = map(Path, sys.argv[1:4])
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.apk"
        with zipfile.ZipFile(base) as zin, zipfile.ZipFile(raw, "w") as zout:
            names = zin.namelist()
            if BUNDLE not in names:
                raise SystemExit(f"{base} has no {BUNDLE}")
            if not any("hermes" in n for n in names if n.startswith("lib/")):
                raise SystemExit("the base APK has no Hermes library: this bundle is Hermes bytecode")
            for info in zin.infolist():
                if info.filename.startswith("META-INF/") and info.filename.rsplit(".", 1)[-1] in ("SF", "RSA", "EC", "DSA", "MF"):
                    continue
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)  # a fresh header (no data-descriptor flags carried over)
                zi.compress_type, zi.external_attr = info.compress_type, info.external_attr
                zout.writestr(zi, bundle.read_bytes() if info.filename == BUNDLE else zin.read(info.filename))
        aligned = Path(tmp) / "aligned.apk"
        subprocess.run([tool("zipalign"), "-f", "-p", "4", str(raw), str(aligned)], check=True)
        ks = Path(tmp) / "qa.jks"
        subprocess.run(["keytool", "-genkeypair", "-keystore", str(ks), "-storepass", "android", "-keypass", "android", "-alias", "qa",
                        "-dname", "CN=BhojanGo QA", "-keyalg", "RSA", "-keysize", "2048", "-validity", "3650"], check=True, capture_output=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([tool("apksigner"), "sign", "--ks", str(ks), "--ks-pass", "pass:android", "--key-pass", "pass:android",
                        "--out", str(out), str(aligned)], check=True)
        subprocess.run([tool("apksigner"), "verify", str(out)], check=True)
    print(f"{out}: {out.stat().st_size // 1024} KB, bundle {bundle.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
