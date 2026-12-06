"""Internal pipe endpoint; the parent must capture stdout and suppress stderr."""
import sys
from .account_identity import load_pin


def main():
    try:
        identity = load_pin()
        sys.stdout.write(identity)
        sys.stdout.flush()
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
