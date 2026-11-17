#!/usr/bin/env python3
"""Collect Stage 0 build/device facts without installing or changing an application."""

import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEVECO = Path("/Applications/DevEco-Studio.app/Contents")


def command(argv, timeout=8):
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return {"exitCode": result.returncode, "output": (result.stdout + result.stderr).strip()}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"exitCode": None, "output": str(error)}


def load_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def elf_machine(path):
    try:
        with path.open("rb") as stream:
            header = stream.read(20)
        if len(header) < 20 or header[:4] != b"\x7fELF" or header[4] != 2:
            return None
        return struct.unpack("<H" if header[5] == 1 else ">H", header[18:20])[0]
    except OSError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk-root", default=os.environ.get("OHOS_SDK_ROOT"))
    parser.add_argument("--qt-ohos-prefix", default=os.environ.get("OH_LADYBIRD_QT_OHOS_PREFIX"))
    parser.add_argument("--qt-host-prefix", default=os.environ.get("OH_LADYBIRD_QT_HOST_PREFIX"))
    parser.add_argument("--expected-sdk-api", type=int, default=23)
    parser.add_argument("--hdc", default=os.environ.get("HDC"))
    parser.add_argument("--device", help="hdc connect key; required if multiple devices are connected")
    parser.add_argument("--output", type=Path, default=ROOT / "build/stage0/environment.json")
    args = parser.parse_args()
    checks = []

    def check(name, passed, detail):
        checks.append({"name": name, "status": "PASS" if passed else "BLOCKED", "detail": detail})

    sdk = Path(args.sdk_root) if args.sdk_root else DEVECO / "sdk/default/openharmony"
    if (sdk / "openharmony/native").is_dir():
        sdk /= "openharmony"
    native = sdk / "native"
    sdk_metadata = load_json(native / "oh-uni-package.json")
    sdk_api = str((sdk_metadata or {}).get("apiVersion", ""))
    check("sdkToolchain", (native / "build/cmake/ohos.toolchain.cmake").is_file(), str(sdk))
    check("sdkApi", args.expected_sdk_api >= 23 and sdk_api == str(args.expected_sdk_api),
          f"installed={sdk_api or 'unknown'}, expected={args.expected_sdk_api}")
    clang = native / "llvm/bin/clang++"
    compiler = command([str(clang), "--version"])
    check("ohosCompiler", compiler["exitCode"] == 0, compiler["output"])

    host_prefix = Path(args.qt_host_prefix) if args.qt_host_prefix else ROOT / ".local/qt-host-6.12.0"
    qmake = host_prefix / "bin/qmake"
    if not qmake.is_file() and not args.qt_host_prefix:
        qmake = Path(shutil.which("qmake") or "/nonexistent/qmake")
    host_version = command([str(qmake), "-query", "QT_VERSION"])
    check("matchingHostQt", host_version["exitCode"] == 0 and host_version["output"].startswith("6.12."),
          host_version["output"])

    qt_prefix = Path(args.qt_ohos_prefix) if args.qt_ohos_prefix else ROOT / ".local/qt-ohos-6.12.0"
    version_file = qt_prefix / "lib/cmake/Qt6/Qt6ConfigVersionImpl.cmake"
    if not version_file.is_file():
        version_file = qt_prefix / "lib/cmake/Qt6/Qt6ConfigVersion.cmake"
    try:
        match = re.search(r'set\(PACKAGE_VERSION\s+"([^"]+)"', version_file.read_text())
        qt_version = match.group(1) if match else None
    except OSError:
        qt_version = None
    check("targetQtVersion", bool(qt_version and qt_version.startswith("6.12.")), qt_version or str(qt_prefix))
    check("qtVersionPair", bool(qt_version and host_version["exitCode"] == 0
          and host_version["output"] == qt_version), f"host={host_version['output']}, target={qt_version}")
    check("qtToolchain", (qt_prefix / "lib/cmake/Qt6/qt.toolchain.cmake").is_file(), str(qt_prefix))
    for name in ("Core", "Gui", "Widgets"):
        library = qt_prefix / f"lib/libQt6{name}.so"
        check(f"arm64Qt{name}", elf_machine(library) == 183, str(library))
    plugin = qt_prefix / "plugins/platforms/libqohos.so"
    check("arm64HarmonyosPlugin", elf_machine(plugin) == 183, str(plugin))
    deployment_candidates = [host_prefix / "bin/harmonydeployqt", qt_prefix / "bin/harmonydeployqt"]
    check("harmonydeployqt", any(path.is_file() for path in deployment_candidates),
          [str(path) for path in deployment_candidates])

    hdc = args.hdc or shutil.which("hdc") or str(sdk / "toolchains/hdc")
    targets_result = command([hdc, "list", "targets"])
    targets = []
    if targets_result["exitCode"] == 0:
        targets = [line.strip() for line in targets_result["output"].splitlines()
                   if line.strip() and line.strip() != "[Empty]" and " " not in line.strip()]
    selected = args.device or (targets[0] if len(targets) == 1 else None)
    check("deviceConnection", bool(selected and selected in targets), targets_result["output"])
    device = {"connectKey": selected, "properties": {}}
    if selected and selected in targets:
        for key in ("const.product.model", "const.product.devicetype", "const.ohos.apiversion",
                    "const.ohos.fullname", "const.product.cpu.abilist"):
            result = command([hdc, "-t", selected, "shell", "param", "get", key])
            device["properties"][key] = result["output"] if result["exitCode"] == 0 else None
        properties = device["properties"]
        check("deviceType", properties.get("const.product.devicetype") in ("2in1", "pc"), properties.get("const.product.devicetype"))
        check("deviceAbi", "arm64-v8a" in (properties.get("const.product.cpu.abilist") or ""), properties.get("const.product.cpu.abilist"))
        api = properties.get("const.ohos.apiversion") or ""
        check("deviceApi", api.isdecimal() and int(api) >= args.expected_sdk_api, api)

    ide = {}
    try:
        info = plistlib.loads((DEVECO / "Info.plist").read_bytes())
        ide = {key: info.get(key) for key in ("CFBundleShortVersionString", "CFBundleVersion")}
    except OSError:
        pass
    report = {
        "schemaVersion": 1,
        "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "host": {"system": platform.system(), "architecture": platform.machine()},
        "deveco": ide,
        "sdk": {"root": str(sdk), "metadata": sdk_metadata, "compiler": compiler},
        "qt": {"hostVersion": host_version, "targetVersion": qt_version, "targetPrefix": str(qt_prefix)},
        "device": device,
        "checks": checks,
        "buildReadiness": "READY" if all(item["status"] == "PASS" for item in checks) else "BLOCKED",
        "gateA": "PENDING_MANUAL_DEVICE_ACCEPTANCE",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    for item in checks:
        print(f"{item['status']:7} {item['name']}: {item['detail']}")
    print(f"Report: {args.output}")
    return 0 if report["buildReadiness"] == "READY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
