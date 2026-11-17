#!/usr/bin/env python3
"""Build the real fixed AVIF/WebP/APNG/GIF dependencies for LibImageDecoders."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    sdk = Path(os.environ["OHOS_SDK_ROOT"])
    if int(json.loads((sdk / "native/oh-uni-package.json").read_text())["apiVersion"]) != 26:
        raise SystemExit("This image baseline requires OHOS SDK API 26")
    lock = json.loads((root / "probes/core/gfx-dependencies.json").read_text())
    prefix = root / ".local/gfx-ohos"
    logs = root / "build/stage1"
    env = os.environ.copy()
    for flag in ("CPPFLAGS", "CFLAGS", "CXXFLAGS", "LDFLAGS"):
        env[flag] = ""
    env["PKG_CONFIG_PATH"] = ""
    env["PKG_CONFIG_LIBDIR"] = str(prefix / "lib/pkgconfig")
    env["PKG_CONFIG_SYSROOT_DIR"] = ""
    for name in ("dav1d", "wuffs"):
        spec = lock[name]
        source = root / ".local/src" / name
        if not source.exists():
            subprocess.run(["git", "clone", "--depth", "1", "--branch", spec["tag"], spec["repository"], str(source)], check=True)
        revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        if revision != spec["revision"]:
            raise SystemExit(f"Unexpected {name} revision; preserve and inspect {source}")
        for patch in sorted((root / "patches" / name).glob("*.patch")):
            if subprocess.run(["git", "-C", str(source), "apply", "--reverse", "--check", str(patch)], capture_output=True).returncode == 0:
                continue
            subprocess.run(["git", "-C", str(source), "apply", "--check", str(patch)], check=True)
            subprocess.run(["git", "-C", str(source), "apply", str(patch)], check=True)
        for filename in spec["licenseFiles"]:
            destination = logs / "licenses" / name / filename
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / filename, destination)
    meson = root / ".local/build-tools/bin/meson"
    if subprocess.check_output([str(meson), "--version"], text=True).strip() != "1.12.1":
        raise SystemExit("Build the pinned Meson 1.12.1 runtime first")
    flags = ["--target=aarch64-linux-ohos26.0.0", f"--sysroot={sdk / 'native/sysroot'}", "-fPIC"]
    llvm = sdk / "native/llvm/bin"
    cross = root / ".local/build-tools/dav1d-ohos.ini"
    cross.write_text("\n".join([
        "[binaries]", f"c = {str(llvm / 'clang')!r}", f"ar = {str(llvm / 'llvm-ar')!r}",
        f"strip = {str(llvm / 'llvm-strip')!r}", f"pkg-config = {shutil.which('pkg-config')!r}",
        "[host_machine]", "system = 'ohos'", "cpu_family = 'aarch64'", "cpu = 'aarch64'", "endian = 'little'",
        "[properties]", "needs_exe_wrapper = true", f"pkg_config_libdir = {str(prefix / 'lib/pkgconfig')!r}",
        "[built-in options]", f"c_args = {flags!r}", f"c_link_args = {flags!r}",
        "b_lto = false", "b_staticpic = true", "b_ndebug = 'true'", ""]))
    build = root / ".local/build/dav1d-ohos"
    command = [str(meson), "setup", str(build), str(root / ".local/src/dav1d"), "--cross-file", str(cross),
               "--prefix", str(prefix), "--libdir", "lib", "--buildtype", "release", "--default-library", "static",
               "-Denable_tests=false", "-Denable_tools=false", "-Denable_examples=false", "-Denable_docs=false"]
    if (build / "meson-private/coredata.dat").exists():
        command.append("--reconfigure")
    for stage, command in [("configure", command), ("build", [str(meson), "compile", "-C", str(build), "-j", "4"]),
                           ("install", [str(meson), "install", "-C", str(build)])]:
        with (logs / f"dav1d-{stage}.log").open("w") as log:
            subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    print(f"Built dav1d {lock['dav1d']['version']} with actual OHOS target", flush=True)
    subprocess.run([sys.executable, str(root / "scripts/bootstrap-gfx-dependencies.py"),
                    "--only", "libpng", "libwebp", "libavif"], env=env, check=True)
    destination = prefix / "include/wuffs/wuffs-v0.3.c"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / ".local/src/wuffs/release/c/wuffs-v0.3.c", destination)
    print(f"Installed Wuffs {lock['wuffs']['version']} C amalgamation; compile with LibImageDecoders", flush=True)


if __name__ == "__main__":
    main()
