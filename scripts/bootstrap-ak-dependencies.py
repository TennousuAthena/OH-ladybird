#!/usr/bin/env python3
"""Fetch the commit-pinned AK dependencies required by the selected source tree."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ladybird-source", type=Path, default=root / ".local/src/ladybird")
    args = parser.parse_args()
    lock = json.loads((root / "probes/ak/dependencies.json").read_text())
    if (args.ladybird_source / "Meta/CMake/vcpkg/overlay-ports/zmij/portfile.cmake").exists():
        lock.update(json.loads((root / "probes/ak/dependencies-60d8303.json").read_text()))
    for name, dependency in lock.items():
        source = root / ".local/src" / name
        if not source.exists():
            source.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "--quiet", str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "remote", "add", "origin", dependency["repository"]], check=True)
            if "subdirectory" in dependency:
                subprocess.run(["git", "-C", str(source), "sparse-checkout", "set", dependency["subdirectory"]], check=True)
            subprocess.run(["git", "-C", str(source), "fetch", "--filter=blob:none", "--depth", "1", "origin",
                            dependency["revision"]], check=True)
            subprocess.run(["git", "-C", str(source), "checkout", "--detach",
                            dependency["revision"]], check=True)
        revision = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        changes = subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip()
        if revision != dependency["revision"] or changes:
            raise SystemExit(f"{name}: unexpected revision or local changes; preserve and inspect {source}")
        print(f"{name} {dependency['version']}: {revision}")


if __name__ == "__main__":
    main()
