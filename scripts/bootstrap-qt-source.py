#!/usr/bin/env python3
"""Validate the pinned Qt source and apply only recorded platform patches."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent.parent
subprocess.run([sys.executable, str(root / 'scripts/apply-recorded-source-patches.py'),
    '--source', str(root / '.local/src/qtbase'),
    '--revision', '025bdad181de241e81bf853c8a2d7bf3d19261a9',
    '--patch-dir', str(root / 'patches/qt')], check=True)
