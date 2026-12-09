"""Run the command-line tool: `python -m indicmask`."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
