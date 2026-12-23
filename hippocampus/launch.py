"""Start Hippocampus by this file's own path: python -E launch.py <command>

`python -m hippocampus` puts the current folder first on Python's import path. Claude Code starts the tools inside
whatever project is open, so a folder there called `hippocampus`, or a file such as `sqlite3.py`, would run instead.
-E makes Python ignore PYTHONPATH, which could name that folder too.
"""
import sys

if not getattr(sys.flags, "safe_path", False):
    del sys.path[0]                   # this file's folder, which Python put ahead of its own library

import importlib.util  # noqa: E402
import os  # noqa: E402

os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"        # see programs.py

# this copy and no other, without putting the folder it is installed in ahead of Python's own library
_here = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("hippocampus", os.path.join(_here, "__init__.py"),
                                               submodule_search_locations=[_here])
_package = importlib.util.module_from_spec(_spec)
sys.modules["hippocampus"] = _package
_spec.loader.exec_module(_package)

from hippocampus.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
