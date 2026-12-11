"""Source entry point for ZBCheck.

Usage:
    python run.py
    python run.py --no-browser --debug
"""

from __future__ import annotations

from launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
