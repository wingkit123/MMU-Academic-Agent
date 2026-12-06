import argparse
import getpass
import keyring
from .client import SERVICE, ACCOUNT

def main():
    parser = argparse.ArgumentParser(description="Manage an independently authorized Moodle REST token in the local OS credential store.")
    parser.add_argument("action", choices=["set", "delete"])
    args = parser.parse_args()
    if args.action == "set":
        backend = keyring.get_keyring()
        if backend.__class__.__module__ != "keyring.backends.Windows":
            raise SystemExit("Windows Credential Manager backend is required; refusing to store the token.")
        token = getpass.getpass("Authorized REST token (input hidden): ").strip()
        if not token:
            raise SystemExit("Empty token; nothing stored.")
        keyring.set_password(SERVICE, ACCOUNT, token)
        print("Token stored in Windows Credential Manager.")
    else:
        keyring.delete_password(SERVICE, ACCOUNT)
        print("Token deleted.")

if __name__ == "__main__":
    main()
