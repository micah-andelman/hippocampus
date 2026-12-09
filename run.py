"""Run Hippocampus straight from a clone, with no install: python run.py <command>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hippocampus.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
