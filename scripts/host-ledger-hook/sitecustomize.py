"""Installed on PYTHONPATH only for descendants of the host ledger launcher."""
import os
import sys

if 'OH_LADYBIRD_HOST_LEDGER' in os.environ:
    try:
        import subprocess
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from host_input_ledger import ENV, append, identity, install_hook
        sys.path.pop(0)
        install_hook()
        append(Path(os.environ[ENV]), 'process', identity(sys.orig_argv))
        subprocess._oh_ledger_armed = True
    except BaseException as error:
        sys.stderr.write(f'主机输入台账初始化失败：{error}\n')
        os._exit(125)
