"""Weekly refresh entry point (same as ``python -m refinerylens.ingest refresh``)."""

import sys

from refinerylens.ingest.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(["refresh", *sys.argv[1:]]))
