"""Bind the user-selected Ego Space 2 to its current browser profile identity."""
import json
import subprocess
from .client import MoodleError
from .ego_runtime import runtime_dir


def bind():
    js = "const x=(await ego.listTaskSpaces()).taskSpaces.filter(s=>s.id===2&&s.createdBy==='user'); console.log('MMU_BIND:'+JSON.stringify(x.map(s=>({id:s.id,profileId:s.profileId}))))"
    try:
        proc = subprocess.run(["ego-browser", "nodejs", "-e", js], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise MoodleError("ego_unavailable", "Ego Browser is unavailable.") from None
    lines = [line.removeprefix("MMU_BIND:") for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.startswith("MMU_BIND:")]
    try:
        if proc.returncode or len(lines) != 1: raise ValueError()
        entries = json.loads(lines[0])
        if not isinstance(entries, list) or len(entries) != 1: raise ValueError()
        item = entries[0]
        if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] != 2 or not isinstance(item.get("profileId"), str) or not item["profileId"]: raise ValueError()
        binding = {"id":2,"profileId":item["profileId"]}
    except (ValueError, TypeError):
        raise MoodleError("space_not_found", "The selected user-owned Space 2 could not be identified.") from None
    path = runtime_dir() / "user-space-2.json"
    if path.exists():
        try:
            if json.loads(path.read_text(encoding="utf-8-sig")) != binding:
                raise MoodleError("space_binding_changed", "Space 2 identity changed; review the binding before continuing.")
        except (OSError, ValueError):
            raise MoodleError("space_binding_invalid", "The existing Space 2 binding is invalid.") from None
    else:
        # Exclusive creation prevents a racing setup from silently replacing a binding.
        try:
            with path.open("x", encoding="utf-8") as stream: json.dump(binding, stream)
        except OSError:
            raise MoodleError("space_binding_unavailable", "Could not safely save the local Space 2 binding.") from None
    return {"status":"bound"}


def main():
    try: print(json.dumps(bind()))
    except MoodleError as error: raise SystemExit(f"{error.code}: {error.message}") from None

if __name__ == "__main__": main()
