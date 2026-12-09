"""Local enrollment; the account ID never enters arguments or output."""
import argparse
import getpass
import json
import sys
import warnings

from .account_identity import canonical_user_id, load_pin
from .backends import EgoBackend
from .client import MoodleError


def main(argv=None):
    parser = argparse.ArgumentParser(description="Enroll a locally authorized Moodle identity.")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--verified-stdin", action="store_true", help="Read one authorized ID from a private stdin pipe and verify it against the designated Ego session.")
    options.add_argument("--verify-existing", action="store_true", help="Verify the existing Windows account pin and bind the designated Ego Space.")
    args = parser.parse_args(argv)
    if args.verified_stdin or args.verify_existing:
        try:
            if args.verified_stdin:
                if sys.stdin.isatty():
                    raise MoodleError("private_pipe_required", "Use a private stdin pipe.")
                value = sys.stdin.read(20)
                identity = canonical_user_id(value.removesuffix("\n"))
            else:
                identity = load_pin()
            result = EgoBackend().call("core_webservice_get_site_info", _enrollment=identity)
        except ValueError:
            print("invalid_account", file=sys.stderr)
            return 1
        except MoodleError as error:
            print(json.dumps({"error": error.code, "transport": error.transport}) if error.transport else error.code, file=sys.stderr)
            return 1
        print(result["status"])
        return 0
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        print("interactive_terminal_required", file=sys.stderr)
        return 1
    try:
        print(
            "Confirm your signed-in account in Moodle first. Enter its Moodle numeric user ID, not your student number.\n"
            "How to find it: open eBwise -> Profile -> Forum posts, then read the digits after 'id=' in the page URL.",
            file=sys.stderr,
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            first = getpass.getpass("Moodle numeric user ID (hidden): ")
            second = getpass.getpass("Repeat the ID (hidden): ")
        first = canonical_user_id(first)
        if first != canonical_user_id(second):
            raise MoodleError("account_mismatch", "The two entries did not match.")
        if input("Have you independently verified this ID belongs to your Moodle account? Type YES: ") != "YES":
            raise MoodleError("confirmation_required", "Account enrollment was not confirmed.")
        result = EgoBackend().call("core_webservice_get_site_info", _enrollment=first)
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        print("account_enrollment_cancelled", file=sys.stderr)
        return 1
    except ValueError:
        print("invalid_account", file=sys.stderr)
        return 1
    except MoodleError as error:
        print(error.code, file=sys.stderr)
        return 1
    print(result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
