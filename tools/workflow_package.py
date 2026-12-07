"""Writes docs/teams-workflow/workflow.zip, the importable workflow, from your own export:

    python3 tools/workflow_package.py <export.zip>

Export the flow in Power Automate (Export > Package (.zip)). The export names you, your tenant,
team, channel and Teams connection; this keeps the flow and replaces all of those, so that the
package can be shared. Whoever imports it picks their own connection, team and channel.
"""
import io
import json
import os
import re
import sys
import zipfile

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "teams-workflow", "workflow.zip")
NAME = "agent-teams-bridge"
GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
PLACEHOLDER_GUID = re.compile(r"00000000-0000-0000-0000-[0-9]{12}")
TEAM = "00000000-0000-0000-0000-000000000000"
CHANNEL = "19:00000000000000000000000000000000@thread.tacv2"
CONNECTION = "shared-teams-00000000000000000000000000000000"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def walk(value, fn, key=None):
    if isinstance(value, dict):
        return {fn(k, None) if GUID.fullmatch(k) else k: walk(v, fn, k) for k, v in value.items()}
    if isinstance(value, list):
        return [walk(v, fn, key) for v in value]
    return fn(value, key) if isinstance(value, str) else value


def sanitize(files):
    """files: {path: bytes} of the export -> the same, with nothing that names its author."""
    guids = {}

    def guid(m):
        g = m.group(0).lower()
        if g == TEAM:
            return g
        return guids.setdefault(g, "00000000-0000-0000-0000-%012d" % (len(guids) + 1))

    def text(s, key):
        if key == "groupId" or (key or "").endswith("/groupId"):
            return s if s.startswith("@") else TEAM
        if key == "channelId" or (key or "").endswith("/channelId"):
            return s if s.startswith("@") else CHANNEL
        if key == "connectionName" and s.startswith("shared-"):
            return CONNECTION
        if key == "displayName":
            return "Microsoft Teams" if EMAIL.search(s) or s == "Microsoft Teams" else NAME
        if key == "creator":
            return "N/A"
        if key == "sourceEnvironment":
            return ""
        return GUID.sub(guid, s)

    out = {}
    # Rename the flow's directory too: its name is the flow's id in the author's environment.
    for path in sorted(files):
        data = walk(json.loads(files[path].decode("utf-8-sig")), text)
        if path == "manifest.json":
            for r in data["resources"].values():
                if r.get("type") == "Microsoft.Flow/flows":
                    r["suggestedCreationType"] = "New"
                elif r.get("type") == "Microsoft.PowerApps/apis/connections":
                    r["details"]["displayName"] = "Microsoft Teams"
        out[GUID.sub(guid, path)] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    problems = leaks(out)
    if problems:
        raise SystemExit("still in the package: " + ", ".join(problems))
    return out


def leaks(files):
    """What in the package could name its author: an empty list when it is clean."""
    found = []
    for path, data in files.items():
        s = path + "\n" + data.decode("utf-8")
        found += [m.group(0) for m in GUID.finditer(s) if not PLACEHOLDER_GUID.fullmatch(m.group(0))]
        found += [m.group(0) for m in EMAIL.finditer(s) if not m.group(0).startswith(("19:", "thread."))
                  and not m.group(0).endswith(("@thread.tacv2", "@thread.skype"))]
        found += re.findall(r"19:[^\"]+@thread\.\w+", s.replace(CHANNEL, ""))
        found += re.findall(r"shared-teams-[0-9a-f]{32}", s.replace(CONNECTION, ""))
    return sorted(set(found))


def read(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist() if not n.endswith("/")}


def write(files, path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # fixed: the same flow gives the same bytes
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
    with open(path, "wb") as f:
        f.write(buf.getvalue())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    write(sanitize(read(sys.argv[1])), OUT)
    print("wrote", os.path.normpath(OUT))
