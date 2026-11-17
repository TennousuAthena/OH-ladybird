#!/usr/bin/env python3
"""Copy an arm64 DSO, removing RPATH/RUNPATH entries without moving other ELF data."""

import argparse
import hashlib
import json
from pathlib import Path
import struct


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.destination.resolve():
        raise SystemExit("Use a separate destination to preserve the upstream library")
    original = args.source.read_bytes()
    data = bytearray(original)
    if len(data) < 64 or data[:6] != b"\x7fELF\x02\x01":
        raise SystemExit("Expected little-endian ELF64")
    elf_type, machine = struct.unpack_from("<HH", data, 16)
    if elf_type != 3 or machine != 183:
        raise SystemExit("Expected an arm64 shared object")
    ph_offset = struct.unpack_from("<Q", data, 32)[0]
    ph_size, ph_count = struct.unpack_from("<HH", data, 54)
    if ph_size != 56 or not 0 < ph_count < 1000 or ph_offset + ph_size * ph_count > len(data):
        raise SystemExit("Invalid ELF program headers")
    dynamic = []
    for index in range(ph_count):
        offset = ph_offset + index * ph_size
        if struct.unpack_from("<I", data, offset)[0] == 2:
            start = struct.unpack_from("<Q", data, offset + 8)[0]
            size = struct.unpack_from("<Q", data, offset + 32)[0]
            if not size or size % 16 or start + size > len(data):
                raise SystemExit("Invalid ELF dynamic segment")
            dynamic.append((start, size))
    if len(dynamic) != 1:
        raise SystemExit("Expected one dynamic segment")
    start, size = dynamic[0]
    entries = []
    removed = 0
    terminated = False
    for offset in range(start, start + size, 16):
        tag, value = struct.unpack_from("<qQ", data, offset)
        if tag == 0:
            terminated = True
            break
        if tag in (15, 29):
            removed += 1
        else:
            entries.append((tag, value))
    if not terminated:
        raise SystemExit("Unterminated ELF dynamic table")
    if removed:
        # Preserve every other tag/value pair and all file offsets. The compacted
        # table ends in DT_NULL, followed by DT_NULL padding of the original size.
        replacement = b"".join(struct.pack("<qQ", *entry) for entry in entries)
        data[start:start + size] = replacement + bytes(size - len(replacement))
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    args.destination.write_bytes(data)
    args.destination.chmod(args.source.stat().st_mode & 0o777)
    print(json.dumps({"source": str(args.source), "destination": str(args.destination),
                      "removedRuntimePathEntries": removed,
                      "sourceSha256": hashlib.sha256(original).hexdigest(),
                      "destinationSha256": hashlib.sha256(data).hexdigest()}, indent=2))


if __name__ == "__main__":
    main()
