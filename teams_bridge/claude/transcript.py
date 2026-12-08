"""Reading the session transcript: to notice that a permission request was answered at the
terminal (Claude Code does not stop a hook that is still waiting when that happens), and the
session's name."""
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


TITLES = {"custom-title": "customTitle", "ai-title": "aiTitle"}  # /rename; the title Claude Code makes


def titles(path, found=None):
    """The session's newest name of each kind, read on from where the last call stopped (found,
    what it returned): {"custom-title": ..., "ai-title": ..., "offset": bytes read}. Only whole
    lines count, so that a line still being written is read next time."""
    found = dict(found or {})
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            offset = found.get("offset", 0) if found.get("offset", 0) <= size else 0  # (a new file)
            f.seek(offset)
            data = f.read()
    except (OSError, TypeError, ValueError):
        return found
    end = data.rfind(b"\n") + 1
    for line in data[:end].splitlines():
        if b'"custom-title"' not in line and b'"ai-title"' not in line:
            continue  # (most lines: not parsed)
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") in TITLES and isinstance(e.get(TITLES[e["type"]]), str):
            found[e["type"]] = e[TITLES[e["type"]]]
    found["offset"] = offset + end
    return found


def name(found):
    """The name you gave the session, else the one Claude Code gave it."""
    return found.get("custom-title") or found.get("ai-title") or ""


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
