#!/usr/bin/env python3
"""Embed small fixtures from the fixed upstream source trees for device checks."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
cases = {
    "gif": ".local/src/ladybird/Tests/LibGfx/test-inputs/gif/minimal-1x1.gif",
    "apng": ".local/src/ladybird/Tests/LibGfx/test-inputs/png/apng-1-frame.png",
    "webp_alpha": ".local/src/ladybird/Tests/LibGfx/test-inputs/webp/semi-transparent-pixel.webp",
    "jxl": ".local/src/ladybird/Tests/LibGfx/test-inputs/jxl/modular_simple_tree_upsample2_10bits_rct.jxl",
    "avif": ".local/src/libavif/tests/data/white_1x1.avif",
}
lines = ["#pragma once", "// Generated from fixed upstream fixtures. See image-probe-fixtures.json."]
record = {}
for name, relative in cases.items():
    data = (root / relative).read_bytes()
    if len(data) > 65536:
        raise SystemExit(f"Fixture exceeds the diagnostic size limit: {relative}")
    record[name] = {"source": relative, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    lines += [f"static constexpr unsigned char fixture_{name}[] {{"]
    lines += ["    " + ", ".join(f"0x{byte:02x}" for byte in data[i:i + 16]) + "," for i in range(0, len(data), 16)]
    lines += ["};"]
Path(sys.argv[1]).write_text("\n".join(lines) + "\n")
(root / "build/stage1/image-probe-fixtures.json").write_text(json.dumps(record, indent=2) + "\n")
