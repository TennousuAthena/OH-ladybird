#!/usr/bin/env python3
"""Build the pinned static TomMath and simdjson dependencies with the OHOS SDK."""
import json
import os
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parents[1]
    sdk = Path(os.environ["OHOS_SDK_ROOT"])
    if int(json.loads((sdk / "native/oh-uni-package.json").read_text())["apiVersion"]) != 26:
        raise SystemExit("This dependency baseline requires OHOS SDK API 26")
    lock = json.loads((root / "probes/core/dependencies.json").read_text())
    env = os.environ.copy()
    for flag in ("CPPFLAGS", "CFLAGS", "CXXFLAGS", "LDFLAGS"):
        env[flag] = ""
    for name in ("libtommath", "simdjson"):
        dependency = lock[name]
        source = root / ".local/src" / name
        if not source.exists():
            source.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "clone", "--depth", "1", "--branch", dependency["tag"],
                            dependency["repository"], str(source)], check=True)
        revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        if revision != dependency["revision"]:
            raise SystemExit(f"{name}: unexpected revision; preserve and inspect {source}")
        for patch in sorted((root / "patches" / name).glob("*.patch")):
            if subprocess.run(["git", "-C", str(source), "apply", "--reverse", "--check", str(patch)],
                              capture_output=True).returncode == 0:
                continue
            subprocess.run(["git", "-C", str(source), "apply", "--check", str(patch)], check=True)
            subprocess.run(["git", "-C", str(source), "apply", str(patch)], check=True)
        build = root / ".local/build" / f"{name}-ohos"
        prefix = root / ".local" / f"{name}-ohos-{dependency['version']}"
        logs = root / "build/stage1"
        logs.mkdir(parents=True, exist_ok=True)
        options = ["-DBUILD_TESTING=OFF", "-DENABLE_CCACHE=OFF", "-DCOMPILE_LTO=OFF"] if name == "libtommath" else ["-DSIMDJSON_DEVELOPER_MODE=OFF"]
        commands = [
            ["cmake", "-S", str(source), "-B", str(build), "-G", "Ninja",
             f"-DCMAKE_TOOLCHAIN_FILE={root / 'cmake/ohos-arm64.cmake'}",
             "-DOH_LADYBIRD_NATIVE_API=26", "-DOH_LADYBIRD_MODERN_CLANG_ROOT=",
             "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
             "-DBUILD_SHARED_LIBS=OFF", f"-DCMAKE_INSTALL_PREFIX={prefix}", *options],
            ["cmake", "--build", str(build), "--parallel", "4"],
            ["cmake", "--install", str(build)],
        ]
        for stage, command in zip(("configure", "build", "install"), commands):
            with (logs / f"{name}-{stage}.log").open("w") as log:
                subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
        print(f"Built {name} {dependency['version']} at {revision} for OHOS")


if __name__ == "__main__":
    main()
