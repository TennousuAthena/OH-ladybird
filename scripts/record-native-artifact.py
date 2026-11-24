#!/usr/bin/env python3
"""Record an already preserved native smoke HAP and compare its built ELF sections."""

import re
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def sections(data):
    if data[:6] != b"\x7fELF\x02\x01":
        raise ValueError("Expected a little-endian ELF64 library")
    offset = struct.unpack_from("<Q", data, 40)[0]
    entry_size, count, names_index = struct.unpack_from("<HHH", data, 58)
    headers = [struct.unpack_from("<IIQQQQIIQQ", data, offset + i * entry_size) for i in range(count)]
    names_header = headers[names_index]
    names = data[names_header[4]:names_header[4] + names_header[5]]
    result = {}
    for header in headers:
        name = names[header[0]:].split(b"\0", 1)[0].decode()
        if header[1] != 8:
            result[name] = data[header[4]:header[4] + header[5]]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hap", type=Path, required=True)
    parser.add_argument("--native-checks", type=Path, required=True)
    parser.add_argument("--runtime-checks", type=Path, required=True)
    parser.add_argument("--signature-log", type=Path, required=True)
    parser.add_argument("--resource-catalog", type=Path)
    parser.add_argument("--resource-checks", type=Path)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--library", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    hap = args.hap.resolve()
    native = json.loads(args.native_checks.read_text())
    runtime = json.loads(args.runtime_checks.read_text())
    signature = args.signature_log.read_text()
    content = hap.read_bytes()
    digest = sha256(content)
    if native["staticChecks"] != "PASS" or native["sha256"] != digest:
        raise ValueError("Static checks must pass for this exact HAP")
    if runtime["runtimeSmoke"] != "PASS":
        raise ValueError("Runtime smoke must pass; failed checks cannot be recorded as success")
    if "verify-app success" not in signature:
        raise ValueError("SDK signature verification has not succeeded")
    resource_record = None
    if args.resource_catalog or args.resource_checks:
        if not args.resource_catalog or not args.resource_checks:
            raise ValueError("Both resource catalog and checks are required")
        catalog_bytes = args.resource_catalog.read_bytes()
        catalog = json.loads(catalog_bytes)
        resource_checks = json.loads(args.resource_checks.read_text())
        if (resource_checks["resourceChecks"] != "PASS" or resource_checks["hapSha256"] != digest
                or resource_checks["catalogSha256"] != sha256(catalog_bytes)
                or len(resource_checks["files"]) != len(catalog["files"])
                or resource_checks["totalBytes"] != catalog["totalBytes"]):
            raise ValueError("Resource checks must pass for this exact HAP and catalog")
        names = {item["name"] for item in runtime["checks"] if item["status"] == "PASS"}
        if not {"uiPackagedResources", "isolatedPackagedResources"}.issubset(names):
            raise ValueError("UI and isolated resource runtime checks must pass")
        resource_record = {"catalog": catalog, "packagingChecks": resource_checks}
    comparisons = []
    with zipfile.ZipFile(hap) as package:
        # Qt plugins retain their generic/imageformats/styles subdirectories.
        # Resolve one exact native entry by basename and reject ambiguity.
        native_entries = {}
        for name in package.namelist():
            if name.startswith("libs/arm64-v8a/") and name.endswith(".so"):
                native_entries.setdefault(Path(name).name, []).append(name)
        for library in args.library:
            original = library.read_bytes()
            entries = native_entries.get(library.name, [])
            if len(entries) != 1:
                raise ValueError(f"Expected one packaged entry for {library.name}; found {entries}")
            packaged = package.read(entries[0])
            before, after = sections(original), sections(packaged)
            match = {name: before[name] == after.get(name) for name in
                     [".text", ".rodata", ".dynsym", ".dynstr", ".dynamic", ".note.gnu.build-id"]
                     if name in before}
            if not match or not all(match.values()):
                raise ValueError(f"Packaged ELF section mismatch: {library.name}: {match}")
            comparisons.append({"library": library.name, "buildPath": str(library.resolve()),
                                "packagedPath": entries[0], "buildSha256": sha256(original),
                                "packagedSha256": sha256(packaged), "matchingSections": match})
    record = {"preservedHap": str(hap), "bytes": len(content), "sha256": digest,
              "signature": "PASS", "profileType": "debug", "staticChecks": "PASS",
              "sharedLibraryCount": len(native["libraries"]), "nativeRuntime": "PASS",
              "scope": args.scope, "gateB": "PENDING", "bundleName": runtime["bundleName"],
              "sdkVersion": "26.0.0", "ladybirdRevision": json.loads((ROOT / "probes/core/dependencies.json").read_text())["ladybirdRevision"],
              "rustVersion": re.search(r'^channel = "([^"]+)"$', (Path(__file__).resolve().parents[1] / "rust-toolchain.toml").read_text(), re.M).group(1), "icuVersion": "78.3",
              "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "resources": resource_record,
              "packagingComparisons": comparisons,
              "dependencies": json.loads((ROOT / "probes/core/dependencies.json").read_text()),
              "gfxDependencies": json.loads((ROOT / "probes/core/gfx-dependencies.json").read_text())
                  if (ROOT / "probes/core/gfx-dependencies.json").is_file() else None,
              "webDependencies": json.loads((ROOT / "probes/core/web-dependencies.json").read_text())
                  if (ROOT / "probes/core/web-dependencies.json").is_file() else None,
              "webFixtures": json.loads((ROOT / "build/stage1/web-probe-fixtures.json").read_text())
                  if (ROOT / "build/stage1/web-probe-fixtures.json").is_file() else None,
              "imageFixtures": json.loads((ROOT / "build/stage1/image-probe-fixtures.json").read_text())
                  if (ROOT / "build/stage1/image-probe-fixtures.json").is_file() else None,
              "patches": {str(path.relative_to(ROOT)): sha256(path.read_bytes())
                          for path in sorted((ROOT / "patches").rglob("*.patch"))},
              "implementationFiles": {str(path.relative_to(ROOT)): sha256(path.read_bytes())
                  for directory in ("probes", "platform", "cmake", "scripts")
                  for path in sorted((ROOT / directory).rglob("*"))
                  if path.is_file() and path.suffix in (".c", ".cpp", ".h", ".cmake", ".map", ".py", ".sh", ".json", ".txt")}}
    for name in ("CMakeLists.txt", "CMakePresets.json", "rust-toolchain.toml"):
        path = ROOT / name
        record["implementationFiles"][name] = sha256(path.read_bytes())
    args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(f"Recorded {len(content)} bytes; SHA256 {digest}; {len(comparisons)} library comparisons")


if __name__ == "__main__":
    main()
