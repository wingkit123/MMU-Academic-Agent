"""Desktop client discovery. Endpoints always come from the application."""
import json
import os
from pathlib import Path

from .client import MoodleError
from .ego_runtime import runtime_dir

BUILTIN_CLIENT_ID = ""
CONFIG_HINT = (r"Use -ClientSecretsPath, MMU_GCAL_CLIENT_ID or "
               r"%LOCALAPPDATA%\MMU-Academic-Agent\runtime\gcal-client-secrets.json.")


def credentials(path=None):
    local = runtime_dir(create=False) / "gcal-client-secrets.json"
    if path is None and os.getenv("MMU_GCAL_CLIENT_ID"):
        return "environment", os.environ["MMU_GCAL_CLIENT_ID"], os.getenv("MMU_GCAL_CLIENT_SECRET")
    if path is None and not local.is_file():
        return ("builtin", BUILTIN_CLIENT_ID, None) if BUILTIN_CLIENT_ID else ("none", None, None)
    try:
        data = json.loads((Path(path) if path is not None else local).read_text(encoding="utf-8-sig"))
        data = data.get("installed", data)
        client, secret = data["client_id"], data.get("client_secret")
        if not isinstance(client, str) or not client.strip() or (secret is not None and not isinstance(secret, str)):
            raise ValueError()
        return "explicit" if path is not None else "local", client, secret
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        raise MoodleError("gcalendar_config_invalid", CONFIG_HINT) from None
