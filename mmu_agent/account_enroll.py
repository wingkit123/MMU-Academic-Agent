"""Local enrollment; the account ID never enters arguments or output."""
import argparse
import json
import os
import sys

from .account_identity import canonical_user_id, load_pin
from .backends import EgoBackend
from .browser_runtime import resolve_cdp_url
from .client import MoodleError
from .http_direct import extract_cdp_session

FIND_ID_HELP = (
    "Find your eBwise User ID\n"
    "\n"
    "1. Open one of your current courses.\n"
    "2. Select Participants.\n"
    "3. Click your own name.\n"
    "4. Look at the address bar.\n"
    "\n"
    "Example only:\n"
    ".../user/view.php?id=123456&course=789\n"
    "\n"
    "Your User ID is 123456.\n"
    "Ignore 789. Do not enter your student number.\n"
)
ACCOUNT_MISMATCH_GUIDE = (
    "account_mismatch: The eBwise account signed in to the dedicated browser does not match the User ID you entered.\n"
    "Check these 4 things before retrying:\n"
    "  1. Make sure you are signed in to your own eBwise account in the dedicated browser window.\n"
    "  2. Keep exactly ONE eBwise tab open (close any extra eBwise tabs).\n"
    "  3. Open one of your current courses -> Participants -> click your own name.\n"
    "  4. Copy only the digits after id= (ignore course= and do not use your student number).\n"
)
ENROLL_HINTS = {
    "login_required": "sign in to eBwise in the dedicated browser window (reload the page if it already shows My courses), then retry.",
    "account_mismatch": "the signed-in eBwise account has a different ID. Check the signed-in account, keep one eBwise tab open, open Participants -> your own name, and use the digits after id=.",
    "account_unverified": "eBwise did not show your own course or forum profile links. Open one of your current courses once in the dedicated window, reload eBwise, and retry.",
    "ambiguous_page": "more than one eBwise tab is open in the dedicated window. Close the extras and retry.",
    "cdp_unavailable": "the dedicated Chrome/Edge window is not running. Run `mmu.cmd start-browser` first.",
    "browser_dependency_missing": "the Chrome/Edge driver is not installed. Run `npm.cmd install --omit=dev` in the repo folder.",
    "session_changed": "the eBwise session changed while checking. Reload eBwise in the dedicated window and retry.",
    "account_not_pinned": "no account is bound yet. Run `mmu.cmd enroll` first.",
    "confirmation_required": "nothing was saved.",
}


EBWISE_ORIGIN = "https://ebwise.mmu.edu.my"


def detect_user_id():
    """Read the signed-in user's own ID from the dedicated browser; None when it cannot be read."""
    try:
        session = extract_cdp_session(resolve_cdp_url(), EBWISE_ORIGIN, extract_sesskey=True, force_refresh=True)
        return canonical_user_id(str(session.get("userid") or ""))
    except (MoodleError, ValueError, OSError):
        return None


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
    detected = detect_user_id()
    if detected is not None:
        print(f"Detected eBwise User ID from your signed-in browser: {detected}", file=sys.stderr)
    else:
        print("Could not detect your User ID automatically. Enter it manually.\n", file=sys.stderr)
        print(FIND_ID_HELP, file=sys.stderr)
    while True:
        try:
            if detected is not None:
                answer = input("Press Enter to use this ID, or type n to enter it manually: ").strip().lower()
                if answer in {"", "y", "yes"}:
                    result = EgoBackend().call("core_webservice_get_site_info", _enrollment=detected)
                    break
                detected = None
                print(FIND_ID_HELP, file=sys.stderr)
            # Shown while typing on purpose: the numeric ID is not a password, and seeing it avoids typos.
            # It is still never written to arguments, logs or command output.
            first = canonical_user_id(input("Enter your eBwise User ID: ").strip())
            if input("Is this the ID from the URL of your own name in a current course? Type YES: ").strip() != "YES":
                raise MoodleError("confirmation_required", "Account enrollment was not confirmed.")
            result = EgoBackend().call("core_webservice_get_site_info", _enrollment=first)
            break
        except (EOFError, KeyboardInterrupt):
            print("account_enrollment_cancelled", file=sys.stderr)
            return 1
        except ValueError:
            print("invalid_account: enter digits only, for example 123456 (not your 10-digit student number).", file=sys.stderr)
            return 1
        except MoodleError as error:
            if error.code == "account_mismatch":
                print(ACCOUNT_MISMATCH_GUIDE, file=sys.stderr)
                try:
                    retry = input("Try entering your eBwise User ID again? [Y/n]: ").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    print("account_enrollment_cancelled", file=sys.stderr)
                    return 1
                if retry in {"", "y", "yes"}:
                    continue
                return 1
            print(error.code + (": " + ENROLL_HINTS[error.code] if error.code in ENROLL_HINTS else ""), file=sys.stderr)
            return 1
    print(result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
