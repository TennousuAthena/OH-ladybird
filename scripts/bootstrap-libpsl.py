#!/usr/bin/env python3
"""Build the fixed public suffix library with the official Meson project for OHOS."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
REVISION = "ba4c49a205408845834b1648ad23c15ee09f722b"
LIST_REVISION = "5db9b65997e3c9230ac4353b01994c2ae9667cb9"
MESON_VERSION = "1.12.1"


def run(*command, log=None):
    if log:
        with (ROOT / "build/stage1" / log).open("w") as output:
            subprocess.run(command, check=True, stdout=output, stderr=subprocess.STDOUT)
    else:
        subprocess.run(command, check=True)


def main():
    sdk = Path(os.environ["OHOS_SDK_ROOT"]).resolve() / "native"
    metadata = json.loads((sdk / "oh-uni-package.json").read_text())
    if metadata["apiVersion"] != "26":
        raise ValueError("This dependency baseline requires SDK API 26")
    source = ROOT / ".local/src/libpsl"
    build = ROOT / ".local/build/libpsl-ohos"
    tools = ROOT / ".local/build-tools"
    (ROOT / "build/stage1").mkdir(parents=True, exist_ok=True)
    if not (source / ".git").exists():
        run("git", "clone", "--depth", "1", "--branch", "0.21.5",
            "https://github.com/rockdaboot/libpsl.git", str(source), log="libpsl-fetch.log")
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if actual != REVISION:
        raise ValueError("Unexpected libpsl revision; existing source is preserved")
    dirty = subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True)
    if dirty.strip():
        raise ValueError("libpsl has local changes; inspect before building")
    run("git", "-C", str(source), "submodule", "update", "--init", "--depth", "1", "list",
        log="libpsl-list-fetch.log")
    actual_list = subprocess.check_output(["git", "-C", str(source / "list"), "rev-parse", "HEAD"], text=True).strip()
    if actual_list != LIST_REVISION:
        raise ValueError("Unexpected public suffix data revision")
    meson = tools / "bin/meson"
    if not meson.exists():
        venv.create(tools, with_pip=True)
        run(str(tools / "bin/python"), "-m", "pip", "install", "--disable-pip-version-check",
            f"meson=={MESON_VERSION}", log="meson-install.log")
    if subprocess.check_output([str(meson), "--version"], text=True).strip() != MESON_VERSION:
        raise ValueError("Unexpected local Meson version")
    pkg_config = shutil.which("pkg-config")
    if not pkg_config or not shutil.which("ninja"):
        raise ValueError("Install pkg-config and Ninja build tools")
    flags = ["--target=aarch64-linux-ohos26.0.0", f"--sysroot={sdk}/sysroot"]
    cross = tools / "ohos-arm64.ini"
    # repr generates Meson string literals, including paths with spaces.
    cross.write_text("\n".join([
        "[binaries]", f"c = {str(sdk / 'llvm/bin/clang')!r}",
        f"cpp = {str(sdk / 'llvm/bin/clang++')!r}", f"ar = {str(sdk / 'llvm/bin/llvm-ar')!r}",
        f"strip = {str(sdk / 'llvm/bin/llvm-strip')!r}", f"pkg-config = {pkg_config!r}",
        "", "[host_machine]", "system = 'ohos'", "cpu_family = 'aarch64'",
        "cpu = 'aarch64'", "endian = 'little'", "", "[properties]", "needs_exe_wrapper = true",
        f"pkg_config_libdir = {str(ROOT / '.local/icu-ohos-78.3/lib/pkgconfig')!r}",
        "", "[built-in options]", f"c_args = {flags!r}", f"cpp_args = {flags!r}",
        f"c_link_args = {flags!r}", f"cpp_link_args = {flags!r}",
        "b_lto = false", "b_pie = false", "b_ndebug = 'true'", ""]))
    command = [str(meson), "setup", str(build), str(source), "--cross-file", str(cross),
               "--prefix", str(ROOT / ".local/libpsl-ohos-0.21.5"), "--buildtype", "release",
               "--default-library", "static", "-Druntime=libicu", "-Dbuiltin=true",
               "-Dtests=false", "-Ddocs=false"]
    if (build / "meson-private/coredata.dat").exists():
        command.append("--reconfigure")
    run(*command, log="libpsl-configure.log")
    run(str(meson), "compile", "-C", str(build), "-j", "4", log="libpsl-build.log")
    run(str(meson), "install", "-C", str(build), log="libpsl-install.log")
    print("Built libpsl 0.21.5 with the locked full public suffix list and ICU 78.3")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"libpsl bootstrap failed: {error}")
