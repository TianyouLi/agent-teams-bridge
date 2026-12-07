"""Reading the session transcript, to notice that a permission request was answered at the
terminal (Claude Code does not stop a hook that is still waiting when that happens)."""
import json
import os

TAIL = 4 * 1024 * 1024  # only the end of the file matters


def entries(path):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - TAIL))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in data.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass  # the partial first line, or a line still being written
    return out


def contents(entry):
    content = (entry.get("message") or {}).get("content")
    return content if isinstance(content, list) else []


def tool_use_id(path, name, tool_input):
    """Id of the newest call of this tool with this input (the request's tool call)."""
    found = None
    for e in entries(path):
        for c in contents(e):
            if c.get("type") == "tool_use" and c.get("name") == name and c.get("input") == tool_input:
                found = c.get("id")
    return found


def answered(path, use_id):
    """True once the transcript has the result of that tool call."""
    return any(c.get("type") == "tool_result" and c.get("tool_use_id") == use_id
               for e in entries(path) for c in contents(e))
