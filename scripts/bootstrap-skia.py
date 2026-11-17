#!/usr/bin/env python3
"""Build a fixed Skia OHOS variant without replacing the CPU baseline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("cpu", "gles"), default="cpu")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    lock = json.loads((root / "probes/core/gfx-dependencies.json").read_text())["skia"]
    sdk = Path(os.environ["OHOS_SDK_ROOT"]).resolve()
    if int(json.loads((sdk / "native/oh-uni-package.json").read_text())["apiVersion"]) != 26:
        raise SystemExit("The pinned Skia backend requires OHOS SDK API 26")
    modern = Path(os.environ["OH_LADYBIRD_MODERN_CLANG_ROOT"]).resolve()
    llvm = sdk / "native/llvm"
    source = root / ".local/src/skia"
    suffix = "-gles" if args.backend == "gles" else ""
    build = root / (".local/build/skia-ohos" + suffix)
    prefix = root / (".local/skia-ohos-148" + suffix)
    gfx = root / ".local/gfx-ohos"
    icu = root / ".local/icu-ohos-78.3"
    logs = root / "build/stage1"
    if not source.exists():
        subprocess.run(["git", "clone", "--filter=blob:none", "--no-checkout", lock["repository"], str(source)], check=True)
        subprocess.run(["git", "-C", str(source), "fetch", "--depth", "1", "origin", lock["revision"]], check=True)
        subprocess.run(["git", "-C", str(source), "checkout", "--detach", lock["revision"]], check=True)
    revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if revision != lock["revision"]:
        raise SystemExit(f"Unexpected Skia source revision; preserve and inspect {source}")
    for patch in sorted((root / "patches/skia").glob("*.patch")):
        if subprocess.run(["git", "-C", str(source), "apply", "--reverse", "--check", str(patch)], capture_output=True).returncode == 0:
            continue
        subprocess.run(["git", "-C", str(source), "apply", "--check", str(patch)], check=True)
        subprocess.run(["git", "-C", str(source), "apply", str(patch)], check=True)
    gn = source / "bin/gn"
    if not gn.exists():
        subprocess.run([str(source / "bin/fetch-gn")], cwd=source, check=True)
    if hashlib.sha256(gn.read_bytes()).hexdigest() != lock["gnSha256"]:
        raise SystemExit("GN binary differs from the fixed macOS arm64 build tool")
    sdk_resource = subprocess.check_output([str(llvm / "bin/clang"), "-print-resource-dir"], text=True).strip()
    modern_resource = subprocess.check_output([str(modern / "clang"), "-print-resource-dir"], text=True).strip()
    target = "--target=aarch64-linux-ohos26.0.0"
    sysroot = f"--sysroot={sdk / 'native/sysroot'}"
    resource = f"-resource-dir={sdk_resource}"
    options = {
        "target_os": "ohos", "target_cpu": "arm64", "is_official_build": True,
        "is_component_build": True, "is_debug": False, "is_trivial_abi": False,
        "cc": str(modern / "clang"), "cxx": str(modern / "clang++"),
        "ar": str(llvm / "bin/llvm-ar"), "host_ar": "/usr/bin/ar",
        "ohos_dependency_prefix": str(gfx),
        "ohos_cflags": [target, sysroot, resource, "-nobuiltininc", "-fPIC", "-fno-addrsig", "-funwind-tables", "-fstack-protector-strong"],
        "ohos_cflags_c": ["-isystem", f"{modern_resource}/include"],
        "ohos_cflags_cc": ["-nostdinc++", "-isystem", str(llvm / "include/libcxx-ohos/include/c++/v1"), "-isystem", f"{modern_resource}/include", "-nostdlib++"],
        "ohos_ldflags": [target, sysroot, resource, f"-fuse-ld={llvm / 'bin/ld.lld'}", "--rtlib=compiler-rt", "-nostdlib++", "-lc++_shared", "-lunwind", "-Wl,--no-undefined", "-Wl,-z,noexecstack",
                         "-Wl,--exclude-libs,libfreetype.a:libpng16.a:libpng.a:libjpeg.a:libharfbuzz.a:libharfbuzz-subset.a:libbrotlidec.a:libbrotlicommon.a"],
        "ohos_include_dirs": [str(gfx / "include"), str(icu / "include")],
        "ohos_lib_dirs": [str(gfx / "lib"), str(icu / "lib"), str(llvm / "lib/aarch64-linux-ohos")],
        "ohos_runtime_libs": ["png16", "brotlidec", "brotlicommon", "m", "dl"],
        "skia_use_freetype": True, "skia_system_freetype2_include_path": str(gfx / "include/freetype2"),
        "skia_use_harfbuzz": True, "skia_use_icu": True, "skia_use_system_icu": True,
        "skia_use_fontconfig": False, "skia_use_expat": False, "skia_use_gl": args.backend == "gles",
        # OHOS supplies the GLES function table explicitly. Skia must not
        # pick a desktop GL loader or link the separately packaged ANGLE EGL.
        "skia_use_egl": False,
        "skia_use_vulkan": False, "skia_use_metal": False, "skia_use_direct3d": False, "skia_use_dawn": False,
        "skia_enable_graphite": False, "skia_use_dng_sdk": False, "skia_use_piex": False,
        "skia_use_wuffs": False, "skia_use_libwebp_decode": False, "skia_use_libwebp_encode": False,
        "skia_use_no_webp_encode": True, "skia_use_jpeg_gainmaps": False,
        "skia_use_lua": False, "skia_use_perfetto": False, "skia_enable_tools": False,
    }
    build.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    (build / "args.gn").write_text("\n".join(f"{key} = {json.dumps(value)}" for key, value in options.items()) + "\n")
    env = os.environ.copy()
    for flag in ("CPPFLAGS", "CFLAGS", "CXXFLAGS", "LDFLAGS"):
        env[flag] = ""
    for stage, command in [("configure", [str(gn), "gen", str(build), f"--root={source}"]),
                           ("build", ["ninja", "-C", str(build), "-j4", "skia", "modules"])]:
        with (logs / f"skia{suffix}-{stage}.log").open("w") as log:
            subprocess.run(command, env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
    (prefix / "lib").mkdir(parents=True, exist_ok=True)
    for component in ("skia", "skparagraph", "skshaper", "skunicode_core", "skunicode_icu"):
        shutil.copy2(build / f"lib{component}.so", prefix / "lib")
    for directory in ("include", "modules", "src"):
        for header in (source / directory).rglob("*.h"):
            destination = prefix / "include/skia" / header.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(header, destination)
    licenses = logs / "licenses/skia"
    licenses.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "LICENSE", licenses)
    # External dependencies are built separately and retain their own notices.
    # skcms source files refer to this repository's root BSD license.
    if (source / "third_party_licenses").exists():
        shutil.copytree(source / "third_party_licenses", licenses / "third_party_licenses", dirs_exist_ok=True)
    provenance = {"schemaVersion": 1, "backend": args.backend, "revision": revision,
                  "gnSha256": lock["gnSha256"], "options": options,
                  "libraries": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                for path in sorted((prefix / "lib").glob("*.so"))}}
    (prefix / "build-provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(f"Built Skia {lock['version']} ({revision}) {args.backend}/text backend for OHOS; GN {lock['gnRevision']}", flush=True)


if __name__ == "__main__":
    main()
