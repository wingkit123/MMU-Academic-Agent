"""Local enrollment; the account ID never enters arguments or output."""
import argparse
import json
import os
import sys

from .account_identity import canonical_user_id, load_pin
from .backends import EgoBackend
from .client import MoodleError

FIND_ID_HELP = (
    "Enter the Moodle numeric user ID of the account you are signed in to (NOT your student number).\n"
    "How to find it:\n"
    "  1. In eBwise, open one of your current-trimester courses (an active subject).\n"
    "  2. Open Participants and click your own name.\n"
    "  3. The address bar shows .../user/view.php?id=<digits>&course=<digits>. Use the digits after id=.\n"
)
ENROLL_HINTS = {
    "login_required": "sign in to eBwise in the dedicated browser window (reload the page if it already shows My courses), then retry.",
    "account_mismatch": "the signed-in eBwise account has a different ID. Check the account in the window, or re-check the ID.",
    "account_unverified": "eBwise did not show your own course or forum profile links. Open one of your current courses once in the dedicated window, reload eBwise, and retry.",
    "ambiguous_page": "more than one eBwise tab is open in the dedicated window. Close the extras and retry.",
    "cdp_unavailable": "the dedicated Chrome/Edge window is not running. Run `mmu.cmd start-browser` first.",
    "browser_dependency_missing": "the Chrome/Edge driver is not installed. Run `npm install --omit=dev` in the repo folder.",
    "session_changed": "the eBwise session changed while checking. Reload eBwise in the dedicated window and retry.",
    "account_not_pinned": "no account is bound yet. Run `mmu.cmd enroll` first.",
    "confirmation_required": "nothing was saved.",
}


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
            hint = ENROLL_HINTS.get(error.code)
            if error.transport:
                print(json.dumps({"error": error.code, "transport": error.transport, **({"hint": hint} if hint else {})}), file=sys.stderr)
            else:
                print(error.code + (": " + hint if hint else ""), file=sys.stderr)
            return 1
        print(result["status"])
        return 0
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        print("interactive_terminal_required", file=sys.stderr)
        return 1
    # Fail before asking for anything when the live browser session is not authorized, so the
    # user is not made to type their ID only to be told the environment was wrong.
    if os.getenv("MMU_BACKEND") not in {"browser", "ego"} or os.getenv("MMU_ALLOW_REAL_DATA") != "yes":
        print("real_data_disabled: run this through `mmu.cmd enroll` (or `mmu.cmd setup`), which sets the local opt-in for you.",
              file=sys.stderr)
        return 1
    try:
        print(FIND_ID_HELP, file=sys.stderr)
        # Shown while typing on purpose: the numeric ID is not a password, and seeing it avoids typos.
        # It is still never written to arguments, logs or command output.
        first = canonical_user_id(input("Moodle numeric user ID: ").strip())
        if input("Is this the ID from the URL of your own name in a current course? Type YES: ").strip() != "YES":
            raise MoodleError("confirmation_required", "Account enrollment was not confirmed.")
        result = EgoBackend().call("core_webservice_get_site_info", _enrollment=first)
    except (EOFError, KeyboardInterrupt):
        print("account_enrollment_cancelled", file=sys.stderr)
        return 1
    except ValueError:
        print("invalid_account: enter digits only, for example 123456 (not your 10-digit student number).", file=sys.stderr)
        return 1
    except MoodleError as error:
        print(error.code + (": " + ENROLL_HINTS[error.code] if error.code in ENROLL_HINTS else ""), file=sys.stderr)
        return 1
    print(result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
