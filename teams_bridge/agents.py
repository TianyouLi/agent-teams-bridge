"""The coding agents the bridge works with. Each is a module describing it (see claude/__init__.py);
to add one (e.g. Codex), write such a module with its hooks and list it here."""
from . import claude

AGENTS = {claude.NAME: claude}


def of(s):
    """The agent of a session."""
    return AGENTS.get(s.get("agent")) or claude


def env_vars():
    """Every agent's own environment variables: a program the bridge starts must not inherit them."""
    return tuple(v for a in AGENTS.values() for v in a.ENV_VARS)
