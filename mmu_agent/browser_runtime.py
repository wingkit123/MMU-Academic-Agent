"""Browser backend routing, loopback CDP validation, and binding helpers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .client import MoodleError, ORIGIN
from .ego_runtime import runtime_dir
from .local_fs import atomic_write_json

DEFAULT_CDP_PORT = 9224
VALID_BROWSER_BACKENDS = frozenset({"cdp", "ego"})


def validate_cdp_url(raw_url):
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise MoodleError("invalid_cdp_url", "CDP endpoint must be a loopback HTTP URL.")
    parsed = urlsplit(raw_url.strip())
    host = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError:
        raise MoodleError("invalid_cdp_url", "CDP endpoint port is invalid.") from None
    if (
        parsed.scheme != "http"
        or host not in {"127.0.0.1", "localhost"}
        or port is None
        or not 1024 <= port <= 65535
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise MoodleError("invalid_cdp_url", "CDP endpoint must be an exact loopback HTTP URL (e.g. http://127.0.0.1:9224).")
    return f"http://{host}:{port}"


def resolve_cdp_url(explicit=None):
    if explicit is not None:
        return validate_cdp_url(explicit)
    env_url = os.getenv("MMU_CDP_URL")
    if env_url is not None and env_url.strip():
        return validate_cdp_url(env_url)
    env_port = os.getenv("MMU_CDP_PORT")
    if env_port is not None and env_port.strip():
        if not env_port.strip().isdigit():
            raise MoodleError("invalid_cdp_url", "MMU_CDP_PORT must be an integer between 1024 and 65535.")
        return validate_cdp_url(f"http://127.0.0.1:{int(env_port.strip())}")
    return f"http://127.0.0.1:{DEFAULT_CDP_PORT}"


def resolve_browser_backend(*, default_when_unset="cdp"):
    raw = os.getenv("MMU_BROWSER_BACKEND")
    if raw is None or not raw.strip():
        if default_when_unset not in VALID_BROWSER_BACKENDS:
            raise MoodleError("invalid_configuration", "Default browser backend must be 'cdp' or 'ego'.")
        return default_when_unset
    value = raw.strip().lower()
    if value not in VALID_BROWSER_BACKENDS:
        raise MoodleError("invalid_configuration", "MMU_BROWSER_BACKEND must be 'cdp' or 'ego'.")
    return value


def node_executable():
    bundled = Path(__file__).resolve().parents[1] / "portable" / "node.exe"
    if bundled.is_file():
        return str(bundled)
    exe = shutil.which("node")
    if not exe:
        raise MoodleError("cdp_unavailable", "Node.js ('node') was not found on PATH.")
    return exe


def browser_runner_command(script_path, *, browser_backend):
    if browser_backend == "cdp":
        return [node_executable(), str(script_path)]
    return ["ego-browser", "nodejs", "-e", "await import(" + json.dumps(Path(script_path).as_uri()) + ")"]


def run_configured_script(exe, script_path, config_global, cfg, *, browser_backend="cdp", timeout):
    """Run a browser .mjs script with ``cfg`` set on ``globalThis[config_global]``; the wrapper is always removed."""
    script_url = Path(script_path).resolve().as_uri()
    wrapper_src = f"globalThis.{config_global} = {json.dumps(cfg)};\nawait import({json.dumps(script_url)});\n"
    with NamedTemporaryFile("w", suffix=".mjs", encoding="utf-8", delete=False) as stream:
        stream.write(wrapper_src)
        wrapper_path = stream.name
    try:
        if browser_backend == "cdp":
            cmd = [exe, wrapper_path]
        else:
            cmd = [exe, "nodejs", "-e", f"await import('{Path(wrapper_path).resolve().as_uri()}')"]
        return subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    finally:
        try:
            os.unlink(wrapper_path)
        except OSError:
            pass


def validate_cdp_binding(item, *, expected_origin=ORIGIN):
    if not isinstance(item, dict) or set(item) != {"backend", "cdpUrl", "origin"}:
        raise MoodleError("invalid_cdp_url", "CDP browser binding is invalid.")
    if item.get("backend") != "cdp" or item.get("origin") != expected_origin:
        raise MoodleError("invalid_cdp_url", "CDP browser binding does not match expected origin.")
    normalized = validate_cdp_url(item.get("cdpUrl"))
    return {"backend": "cdp", "cdpUrl": normalized, "origin": expected_origin}


def cdp_binding(*, expected_origin=ORIGIN):
    try:
        path = runtime_dir() / "cdp-binding.json"
        return validate_cdp_binding(json.loads(path.read_text(encoding="utf-8")), expected_origin=expected_origin)
    except (OSError, ValueError):
        raise MoodleError("cdp_not_configured", "The dedicated Chrome/Edge CDP session has not been verified locally.") from None


def store_cdp_binding(item, *, expected_origin=ORIGIN):
    checked = validate_cdp_binding(item, expected_origin=expected_origin)
    path = runtime_dir() / "cdp-binding.json"
    try:
        atomic_write_json(path, checked)
    except OSError:
        raise MoodleError("local_storage_unavailable", "The CDP browser binding could not be saved.") from None
