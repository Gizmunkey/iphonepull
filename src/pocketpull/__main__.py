"""Allow running PocketPull via `python -m pocketpull`."""

from pocketpull.app import main

if __name__ == "__main__":
    raise SystemExit(main())
