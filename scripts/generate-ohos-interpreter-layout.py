#!/usr/bin/env python3
"""Extract folded layout constants from the target compiler's LLVM IR."""

import argparse
from pathlib import Path
import re


def decode_llvm_string(value):
    result = bytearray()
    index = 0
    while index < len(value):
        if value[index] == "\\":
            result.append(int(value[index + 1:index + 3], 16))
            index += 3
        else:
            result.append(ord(value[index]))
            index += 1
    if not result or result[-1] != 0:
        raise ValueError("Expected a terminated LLVM format string")
    return result[:-1].decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ir = args.input.read_text()
    if not re.search(r'target triple = "aarch64[^"\n]*ohos[^"\n]*"', ir):
        raise ValueError("Layout must come from the aarch64 OHOS compiler target")
    strings = {name: decode_llvm_string(value) for name, value in re.findall(
        r'^(@[\w.]+) = .*?constant \[\d+ x i8\] c"(.*?)"', ir, re.MULTILINE)}
    match = re.search(r'^define [^\n]*@main\([^\n]*\)[^\n]*\{\n(.*?)^}', ir, re.MULTILINE | re.DOTALL)
    if not match:
        raise ValueError("Cannot find target layout main()")
    body = match.group(1)
    if re.search(r'^\s*(?:br|switch|indirectbr|invoke|callbr)\b', body, re.MULTILINE):
        raise ValueError("Layout still has runtime control flow; refusing to guess constants")
    lines = []
    count = 0
    for instruction in body.splitlines():
        if "@ohos_layout_emit_" not in instruction:
            continue
        call = re.search(r'@ohos_layout_emit_(string|signed_value|value)\((.*)\)', instruction)
        if not call:
            raise ValueError(f"Unrecognized layout emission: {instruction}")
        string_ref = re.search(r'ptr[^,]*?(@[\w.]+)', call.group(2))
        if not string_ref or string_ref.group(1) not in strings:
            raise ValueError("Layout format did not fold to a constant string")
        text = strings[string_ref.group(1)]
        if call.group(1) in ("value", "signed_value"):
            argument = re.search(r', i64(?: [a-z_]+)* (-?\d+)\s*$', call.group(2))
            if not argument:
                raise ValueError(f"Layout value did not fold to an integer: {instruction}")
            value = int(argument.group(1))
            if call.group(1) == "value":
                value %= 1 << 64
            if text.count("{}") == 1:
                text = text.replace("{}", str(value))
            elif text.count("{:X}") == 1:
                if value < 0:
                    raise ValueError("Negative signed hexadecimal layout value is unsupported")
                text = text.replace("{:X}", f"{value:X}")
            else:
                raise ValueError(f"Unsupported layout format: {text}")
        lines.append(text)
        count += 1
    if count < 100:
        raise ValueError(f"Incomplete layout: only {count} emissions")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n")
    print(f"Extracted {count} target OHOS layout emissions")


if __name__ == "__main__":
    main()
