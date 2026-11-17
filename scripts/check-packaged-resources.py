#!/usr/bin/env python3
"""Compare signed HAP resources with the upstream resource-copy catalog."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hap", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    catalog_bytes = args.catalog.read_bytes()
    catalog = json.loads(catalog_bytes)
    expected = {"resources/resfile/Lagom/" + item["path"]: item for item in catalog["files"]}
    if len(expected) != len(catalog["files"]):
        raise ValueError("Duplicate catalog path")
    comparisons, errors = [], []
    with zipfile.ZipFile(args.hap) as package:
        entries = [item for item in package.infolist() if "/Lagom/" in item.filename and not item.is_dir()]
        names = [item.filename for item in entries]
        if len(set(names)) != len(names):
            errors.append("Duplicate resource ZIP entry")
        if set(names) != set(expected):
            errors.append("Packaged resource paths differ from catalog")
        for entry in entries:
            item = expected.get(entry.filename)
            if item is None:
                continue
            data = package.read(entry)
            digest = hashlib.sha256(data).hexdigest()
            matched = len(data) == item["bytes"] and digest == item["sha256"]
            comparisons.append({"path": entry.filename, "bytes": len(data), "sha256": digest, "matched": matched})
            if not matched:
                errors.append("Resource byte mismatch: " + entry.filename)
    report = {"hap": str(args.hap.resolve()), "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
              "catalogSha256": hashlib.sha256(catalog_bytes).hexdigest(),
              "files": comparisons, "totalBytes": sum(item["bytes"] for item in comparisons),
              "errors": errors, "resourceChecks": "FAIL" if errors else "PASS"}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"{report['resourceChecks']}: {len(comparisons)} resources, {report['totalBytes']} bytes")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
