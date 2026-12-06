"""Candidate Moodle 4.x course-state parser; not connected to the live backend."""
import json

MAX_STATE_BYTES = 2_000_000
MATERIAL_TYPES = frozenset({"resource", "folder", "url", "page", "book", "imscp"})


def parse_course_state(raw: str, course_id: int) -> dict:
    """Return minimal visible module metadata, never file content or internal state."""
    if type(course_id) is not int or course_id <= 0 or not isinstance(raw, str):
        raise ValueError("Invalid course state input")
    if len(raw.encode("utf-8")) > MAX_STATE_BYTES:
        raise ValueError("Course state exceeds size limit")
    try:
        state = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Invalid course state JSON") from None
    if not isinstance(state, dict) or not isinstance(state.get("course"), dict):
        raise ValueError("Course identity mismatch")
    actual_id = state["course"].get("id")
    if not ((type(actual_id) is int and actual_id == course_id) or (type(actual_id) is str and actual_id == str(course_id))):
        raise ValueError("Course identity mismatch")
    modules = state.get("cm")
    if not isinstance(modules, list) or len(modules) > 10000:
        raise ValueError("Invalid course module list")
    result = {"assignments": [], "materials": [], "coverage": "visible_course_module_metadata_only", "complete": False}
    seen = set()
    for module in modules:
        if not isinstance(module, dict):
            raise ValueError("Invalid course module")
        if type(module.get("visible")) is not bool or type(module.get("uservisible")) is not bool:
            raise ValueError("Invalid module visibility metadata")
        if module["visible"] is not True or module["uservisible"] is not True:
            continue
        module_type, module_id, name = module.get("module"), module.get("id"), module.get("name")
        if not isinstance(module_type, str):
            raise ValueError("Invalid module type")
        if module_type != "assign" and module_type not in MATERIAL_TYPES:
            continue
        if type(module_id) is not int or module_id <= 0 or not isinstance(name, str) or len(name) > 4096:
            raise ValueError("Invalid visible module metadata")
        if module_id in seen:
            raise ValueError("Duplicate course module")
        seen.add(module_id)
        section = module.get("sectionnumber")
        if type(section) is not int or section < 0:
            raise ValueError("Invalid section number")
        item = {"id": module_id, "name": name, "module": module_type, "sectionnumber": section}
        result["assignments" if module_type == "assign" else "materials"].append(item)
    return result
