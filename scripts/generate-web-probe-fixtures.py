#!/usr/bin/env python3
"""Create private test-only TLS material and deterministic network/audio fixtures."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / ".local/web-probe-tls"
DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
DIRECTORY.chmod(0o700)


def openssl(*arguments):
    subprocess.run(["openssl", *arguments], cwd=DIRECTORY, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


for name in ("ca", "untrusted-ca"):
    if not (DIRECTORY / f"{name}.pem").exists():
        openssl("req", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "3650", "-nodes",
                "-subj", f"/CN=OH-Ladybird local test {name}",
                "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                "-keyout", f"{name}.key", "-out", f"{name}.pem")
if not (DIRECTORY / "server.pem").exists():
    openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=localhost",
            "-keyout", "server.key", "-out", "server.csr")
    (DIRECTORY / "server.ext").write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost\n")
    openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
            "-set_serial", "1", "-days", "3650", "-sha256", "-extfile", "server.ext", "-out", "server.pem")
for path in DIRECTORY.iterdir():
    path.chmod(0o600)

output = Path(sys.argv[1])
lines = ["// Test-only credentials; never a browser trust store or production server key.", "#pragma once"]
hashes = {}
for name, filename in (("test_ca", "ca.pem"), ("untrusted_ca", "untrusted-ca.pem"),
                       ("server_certificate", "server.pem"), ("server_key", "server.key")):
    data = (DIRECTORY / filename).read_bytes()
    hashes[filename] = hashlib.sha256(data).hexdigest()
    lines.append(f'inline constexpr char {name}[] = R"OH_TEST_PEM({data.decode()})OH_TEST_PEM";')

payload = "Verified HTTPS 中文 on OHOS".encode()
pcm = b"".join(struct.pack("<hh", 1000 if i % 2 else -1000, 2000 if i % 2 else -2000) for i in range(128))
wave = (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 48000, 192000, 4, 16)
        + b"data" + struct.pack("<I", len(pcm)) + pcm)
fixtures = {"https_body": payload, "https_gzip_body": gzip.compress(payload, mtime=0), "pcm_wave": wave}
for name, data in fixtures.items():
    lines.append(f"inline constexpr unsigned char {name}[] = {{" + ",".join(map(str, data)) + "};")
    hashes[name] = hashlib.sha256(data).hexdigest()
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text("\n".join(lines) + "\n")
(ROOT / "build/stage1/web-probe-fixtures.json").write_text(json.dumps({"sha256": hashes,
    "scope": "Test-only CA and localhost leaf, separate untrusted CA, gzip UTF-8 body and 128 stereo PCM frames"}, indent=2) + "\n")
