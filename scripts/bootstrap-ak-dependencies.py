#!/usr/bin/env python3
"""Fetch the four official, commit-pinned AK dependencies without changing existing sources."""
import json
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parent.parent
    lock = json.loads((root / "probes/ak/dependencies.json").read_text())
    for name, dependency in lock.items():
        source = root / ".local/src" / name
        if not source.exists():
            source.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "clone", "--no-checkout", "--depth", "1",
                            dependency["repository"], str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "fetch", "--depth", "1", "origin",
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
