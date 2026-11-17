#!/usr/bin/env python3
"""Check packaged OHOS ELF architecture, runtime paths, and static dependency closure."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_libraries(library_dir, sdk_native):
    readelf = sdk_native / "llvm/bin/llvm-readelf"
    libraries = sorted(library_dir.rglob("*.so"))
    bundled = {path.name for path in libraries}
    system = {path.name for path in (sdk_native / "sysroot/usr/lib").rglob("*.so")}
    if not readelf.is_file() or not system:
        raise ValueError(f"Incomplete OHOS SDK native directory: {sdk_native}")
    entries = []
    errors = []
    if not libraries:
        errors.append("No packaged shared libraries found")
    if len(bundled) != len(libraries):
        errors.append("Duplicate shared library filenames require a loader namespace audit")
    for library in libraries:
        with library.open("rb") as stream:
            header = stream.read(20)
        arm64 = len(header) == 20 and header[:6] == b"\x7fELF\x02\x01" and struct.unpack("<H", header[18:20])[0] == 183
        if not arm64:
            errors.append(f"Not little-endian arm64 ELF: {library.relative_to(library_dir)}")
            continue
        result = subprocess.run([str(readelf), "-d", str(library)], capture_output=True, text=True, timeout=10)
        if result.returncode:
            errors.append(f"Cannot read dynamic section: {library.relative_to(library_dir)}")
            continue
        needed = re.findall(r"Shared library: \[([^]]+)\]", result.stdout)
        runtime_paths = re.findall(r"Library (?:runpath|rpath): \[([^]]+)\]", result.stdout)
        missing = sorted(set(needed) - bundled - system)
        if missing:
            errors.append(f"Missing dependencies of {library.name}: {', '.join(missing)}")
        if runtime_paths:
            errors.append(f"Unexpected runtime path in HAP library {library.name}: {runtime_paths}")
        entries.append({"path": str(library.relative_to(library_dir)), "arm64Elf": arm64,
                        "bytes": library.stat().st_size, "needed": needed, "runtimePaths": runtime_paths,
                        "providedBySdk": sorted((set(needed) & system) - bundled), "missing": missing})
    if "libc++_shared.so" not in bundled:
        errors.append("The shared STL strategy requires bundled libc++_shared.so")
    return entries, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library-dir", type=Path, default=ROOT / "build/ohos-qt-probe/harmonyos-build/entry/libs/arm64-v8a")
    parser.add_argument("--hap", type=Path, help="Inspect the final HAP, including Hvigor's generated entry library")
    parser.add_argument("--sdk-native", type=Path, default=Path(os.environ.get("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony")) / "native")
    parser.add_argument("--output", type=Path, default=ROOT / "build/stage0/native-libraries.json")
    args = parser.parse_args()
    source = {"libraryDirectory": str(args.library_dir)}
    try:
        if args.hap:
            source = {"hap": str(args.hap.resolve()), "bytes": args.hap.stat().st_size,
                      "sha256": sha256(args.hap),
                      "signature": "NOT_CHECKED"}
            with tempfile.TemporaryDirectory(prefix="oh-ladybird-hap-") as directory:
                library_dir = Path(directory)
                archive_errors = []
                with zipfile.ZipFile(args.hap) as package:
                    bad_entry = package.testzip()
                    source["zipIntegrity"] = "FAIL" if bad_entry else "PASS"
                    if bad_entry:
                        archive_errors.append(f"HAP ZIP checksum failed: {bad_entry}")
                    seen = set()
                    for entry in package.infolist():
                        if not entry.filename.endswith(".so"):
                            continue
                        parts = entry.filename.split("/")
                        if (len(parts) < 3 or parts[:2] != ["libs", "arm64-v8a"]
                                or any(part in ("", ".", "..") for part in parts)
                                or "\\" in entry.filename):
                            archive_errors.append(f"Unexpected native library path: {entry.filename}")
                            continue
                        if entry.filename in seen:
                            archive_errors.append(f"Duplicate HAP ZIP entry: {entry.filename}")
                            continue
                        seen.add(entry.filename)
                        target = library_dir.joinpath(*parts)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(package.read(entry))
                entries, errors = check_libraries(library_dir, args.sdk_native)
                errors.extend(archive_errors)
        else:
            entries, errors = check_libraries(args.library_dir, args.sdk_native)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"Native library inspection failed: {error}\n")
    report = {"schemaVersion": 1, **source, "libraries": entries,
              "errors": errors, "staticChecks": "PASS" if not errors else "FAIL",
              "deviceLoading": "PENDING"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"{report['staticChecks']}: {len(entries)} arm64 libraries; report: {args.output}")
    for error in errors:
        print(error)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
