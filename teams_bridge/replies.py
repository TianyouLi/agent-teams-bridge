"""Turning what you type on the phone into answers for the agent (no I/O here)."""
import re


def clip(text, limit):
    """The agent's text as lines for a post, cut at limit characters."""
    text = (text or "").strip()
    if len(text) > limit:
        text = text[:limit] + "\n… (%d more characters in the terminal)" % (len(text) - limit)
    return [x for x in text.splitlines() if x.strip()] or ["(no text)"]


def question_lines(questions):
    lines = []
    for i, q in enumerate(questions, 1):
        lines.append(("Q%d: " % i if len(questions) > 1 else "") + q.get("question", "")
                     + (" (several: 1,3)" if q.get("multiSelect") else ""))
        lines += ["%d. %s — %s" % (j, o.get("label", ""), o.get("description", ""))
                  for j, o in enumerate(q.get("options") or [], 1)]
    many = ", one line per question" if len(questions) > 1 else ""
    return lines + ["— reply with a number%s, or your own words" % many]


def parse_answers(questions, text):
    """AskUserQuestion answers: "2" picks option 2, "1,3" several (multiSelect), anything else is
    your own answer. With several questions, one line per question."""
    lines = [x.strip() for x in text.splitlines() if x.strip()] if len(questions) > 1 else [text.strip()]
    answers = {}
    for i, q in enumerate(questions):
        a = lines[i] if i < len(lines) else ""
        labels = [o.get("label", "") for o in q.get("options") or []]
        picks = re.split(r"[,，\s]+", a) if q.get("multiSelect") else [a]
        if picks and all(p.isdigit() and 1 <= int(p) <= len(labels) for p in picks):
            a = ", ".join(labels[int(p) - 1] for p in picks)
        answers[q.get("question", "")] = a
    return answers


def parse_permission(text):
    """PermissionRequest decision: y/yes/ok/allow (or 是/好/可以/允许/同意) allows, anything else denies."""
    t = text.strip()
    if re.match(r"(?i)(y|yes|ok|allow)\b|(是|好|可以|允许|同意)", t):
        return {"behavior": "allow"}
    reason = re.sub(r"(?i)^(n|no|deny)\b\s*|^(不|否|拒绝)\s*", "", t) or "no reason given"
    return {"behavior": "deny", "message": "The user denied this from Teams: " + reason}


def trailer(message):
    """The last line of a post: does the agent's reply ask you something?"""
    if (message or "").rstrip().rstrip("*_`").endswith(("?", "？")):
        return "— reply here to answer"
    return "— nothing is needed from you; reply here only to give it more to do"
