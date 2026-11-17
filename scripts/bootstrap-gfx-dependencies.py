#!/usr/bin/env python3
"""Build the pinned compression, image and font dependencies for OHOS."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import shutil


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", help="Build selected dependencies in dependency order")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sdk = Path(os.environ["OHOS_SDK_ROOT"])
    if int(json.loads((sdk / "native/oh-uni-package.json").read_text())["apiVersion"]) != 26:
        raise SystemExit("This baseline requires OHOS SDK API 26")
    lock = json.loads((root / "probes/core/gfx-dependencies.json").read_text())
    prefix = root / ".local/gfx-ohos"
    icu = root / ".local/icu-ohos-78.3"
    options = {
        "zlib": ["-DZLIB_BUILD_EXAMPLES=OFF"],
        "brotli": ["-DBROTLI_BUILD_TOOLS=OFF", "-DBROTLI_DISABLE_TESTS=ON"],
        "libpng": ["-DPNG_SHARED=OFF", "-DPNG_STATIC=ON", "-DPNG_TESTS=OFF", "-DPNG_TOOLS=OFF", "-DPNG_EXECUTABLES=OFF"],
        "freetype": ["-DFT_REQUIRE_ZLIB=ON", "-DFT_REQUIRE_PNG=ON", "-DFT_REQUIRE_BROTLI=ON", "-DFT_DISABLE_BZIP2=ON", "-DFT_DISABLE_HARFBUZZ=ON"],
        "harfbuzz": ["-DHB_HAVE_FREETYPE=ON", "-DHB_HAVE_ICU=ON", "-DHB_BUILD_UTILS=OFF", "-DHB_BUILD_SUBSET=ON"],
        "libjpeg-turbo": ["-DENABLE_SHARED=OFF", "-DENABLE_STATIC=ON", "-DWITH_TOOLS=OFF", "-DWITH_TESTS=OFF"],
        "woff2": ["-DNOISY_LOGGING=OFF"],
        "libwebp": ["-DWEBP_BUILD_ANIM_UTILS=OFF", "-DWEBP_BUILD_CWEBP=OFF", "-DWEBP_BUILD_DWEBP=OFF",
                    "-DWEBP_BUILD_GIF2WEBP=OFF", "-DWEBP_BUILD_IMG2WEBP=OFF", "-DWEBP_BUILD_VWEBP=OFF",
                    "-DWEBP_BUILD_WEBPINFO=OFF", "-DWEBP_BUILD_WEBPMUX=OFF", "-DWEBP_BUILD_LIBWEBPMUX=ON",
                    "-DWEBP_BUILD_EXTRAS=OFF", "-DWEBP_BUILD_FUZZTEST=OFF", "-DWEBP_ENABLE_SIMD=ON"],
        "libavif": ["-DAVIF_CODEC_DAV1D=SYSTEM", "-DAVIF_LIBYUV=OFF", "-DAVIF_BUILD_APPS=OFF",
                    "-DAVIF_BUILD_TESTS=OFF", "-DAVIF_BUILD_EXAMPLES=OFF", "-DAVIF_BUILD_MAN_PAGES=OFF"],
    }
    base_order = ("zlib", "brotli", "libpng", "freetype", "harfbuzz", "libjpeg-turbo", "woff2")
    order = base_order + ("libwebp", "libavif")
    selected = set(args.only or base_order)
    if selected - set(order):
        raise SystemExit(f"Unknown dependencies: {sorted(selected - set(order))}")
    env = os.environ.copy()
    for flag in ("CPPFLAGS", "CFLAGS", "CXXFLAGS", "LDFLAGS"):
        env[flag] = ""
    env["PKG_CONFIG_PATH"] = ""
    env["PKG_CONFIG_LIBDIR"] = f"{prefix}/lib/pkgconfig:{icu}/lib/pkgconfig"
    env["PKG_CONFIG_SYSROOT_DIR"] = ""
    logs = root / "build/stage1"
    logs.mkdir(parents=True, exist_ok=True)
    for name in order:
        if name not in selected:
            continue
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
        configure = ["cmake", "-S", str(source), "-B", str(build), "-G", "Ninja",
                     f"-DCMAKE_TOOLCHAIN_FILE={root / 'cmake/ohos-arm64.cmake'}",
                     "-DOH_LADYBIRD_NATIVE_API=26", "-DOH_LADYBIRD_MODERN_CLANG_ROOT=",
                     "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
                     "-DCMAKE_POLICY_VERSION_MINIMUM=3.5", "-DBUILD_SHARED_LIBS=OFF",
                     f"-DCMAKE_INSTALL_PREFIX={prefix}", f"-DCMAKE_PREFIX_PATH={prefix};{icu}",
                     f"-DCMAKE_FIND_ROOT_PATH={prefix};{icu}", f"-DZLIB_LIBRARY={prefix}/lib/libz.a",
                     f"-DZLIB_INCLUDE_DIR={prefix}/include", *options[name]]
        for stage, command in [("configure", configure),
                               ("build", ["cmake", "--build", str(build), "--parallel", "4"]),
                               ("install", ["cmake", "--install", str(build)])]:
            with (logs / f"{name}-{stage}.log").open("w") as log:
                subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
        for filename in dependency["licenseFiles"]:
            destination = logs / "licenses" / name / filename
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / filename, destination)
        print(f"Built {name} {dependency['version']} at {revision} for OHOS", flush=True)


if __name__ == "__main__":
    main()
