"""HTTP, Microsoft login (device code, refresh) and Graph calls."""
import base64
import email.utils
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

# .default: whatever your tenant granted the app. Asking for a scope it did not grant fails the
# whole request (AADSTS65001), and tenants differ (e.g. Channel.ReadBasic.All is often missing).
# The bridge needs ChannelMessage.Read.All and ChannelMessage.Send; setup also uses Team.ReadBasic.All.
SCOPE = "https://graph.microsoft.com/.default offline_access"


class LoginError(RuntimeError):
    """Not logged in, or the login expired: `teams-bridge login` is needed."""


def http(url, data=None, headers=None, form=False, clock=True):
    """GET, or POST data as JSON (form=True: as a form). Returns the decoded JSON reply.
    clock=False: write nothing (the clock offset is not noted)."""
    headers = dict(headers or {})
    body = None
    if data is not None and form:
        body = urllib.parse.urlencode(data).encode()
    elif data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=60) as r:
        text = r.read()
        try:
            if clock:
                note_clock(r.headers.get("Date"))
        except OSError:  # the request went through; a clock that is not saved does not matter
            pass
    return json.loads(text) if text.strip() else {}


def note_clock(date):
    """Remember how far this machine's clock is from the server's, so that things done here can
    be ordered against Teams messages, whose ids are server times in ms. A Date header has whole
    seconds and is made before the reply arrives, so every reading is a little low: keep the
    highest, unless the clock here jumped."""
    try:
        offset = email.utils.parsedate_to_datetime(date).timestamp() - time.time()
    except (TypeError, ValueError):
        return
    known = config.read_json(config.CLOCK, {}).get("offset")
    if known is None or known < offset or abs(offset - known) >= 5:
        config.write_json(config.CLOCK, {"offset": offset})


def teams_now():
    """Now, as a Teams message id would say it (ms, server clock)."""
    return int((time.time() + config.read_json(config.CLOCK, {}).get("offset", 0)) * 1000)


def retry_after(e, default=60, most=300):
    """Seconds to wait after a throttled request (HTTP 429): Retry-After is seconds or a date."""
    value = (e.headers.get("Retry-After") if e.headers else None) or ""
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = email.utils.parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError):
            seconds = default
    return max(1.0, min(most, seconds))


def oauth(c, step, **fields):
    """A step of the Microsoft login. Returns its JSON answer; an error is an answer with "error"."""
    url = "%s/%s/oauth2/v2.0/%s" % (c["login"], c["tenant"], step)
    try:
        return http(url, dict(client_id=c["client_id"], **fields), form=True)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except ValueError:  # not JSON, e.g. a proxy's error page
            return {"error": "http_%d" % e.code, "error_description": "HTTP %d %s" % (e.code, e.reason)}
        finally:
            e.close()  # (its connection)
    except (OSError, ValueError) as e:  # no network, proxy, timeout
        return {"error": "network", "error_description": "cannot reach %s: %s" % (c["login"], e)}


def save_token(t, old=None):
    t["expires_at"] = time.time() + int(t.get("expires_in", 3600)) - 120
    if old and not t.get("refresh_token"):  # a refresh may come without a new one: keep the old
        t["refresh_token"] = old.get("refresh_token")
    config.write_json(config.TOKEN, t)


def login():
    c = config.load()
    dc = oauth(c, "devicecode", scope=SCOPE)
    if "device_code" not in dc:
        sys.exit("login failed: %s" % dc.get("error_description", dc))
    print(dc["message"], flush=True)
    while True:
        time.sleep(dc.get("interval", 5))
        t = oauth(c, "token", device_code=dc["device_code"],
                  grant_type="urn:ietf:params:oauth:grant-type:device_code")
        if "access_token" in t:
            save_token(t)
            print("logged in")
            return
        if t.get("error") not in ("authorization_pending", "slow_down"):
            sys.exit("login failed: %s" % t.get("error_description", t))


def access_token(refresh=False):
    """The access token, refreshed when it expired (or refresh=True: Graph refused it). One
    process refreshes at a time; the others then use its token."""
    t = config.read_json(config.TOKEN)
    if not isinstance(t, dict) or "access_token" not in t:
        raise LoginError("not logged in: run `teams-bridge login`")
    if refresh or time.time() > t.get("expires_at", 0):
        with config.lock(config.TOKEN + ".lock", stale_seconds=90):
            again = config.read_json(config.TOKEN) or t
            if again.get("access_token") != t["access_token"] and time.time() < again.get("expires_at", 0):
                return again["access_token"]  # another process just refreshed it
            if not again.get("refresh_token"):
                raise LoginError("login expired: run `teams-bridge login`")
            n = oauth(config.load(), "token", grant_type="refresh_token", refresh_token=again["refresh_token"], scope=SCOPE)
            if "access_token" not in n:
                if n.get("error") == "network" or str(n.get("error", "")).startswith("http_5"):
                    raise OSError(n.get("error_description"))  # not the login's fault: try again later
                raise LoginError("login expired, run `teams-bridge login`: %s" % n.get("error_description", n))
            save_token(n, again)
            t = n
    return t["access_token"]


def my_id():
    """Your Azure AD object id, read from the token (needs no extra permission)."""
    payload = access_token().split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["oid"]


def call(c, path, data=None):
    """A Graph request as you. A token Graph refuses (401: revoked, or a policy) is refreshed once."""
    try:
        return http(c["graph"] + path, data, {"Authorization": "Bearer " + access_token()})
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise
    return http(c["graph"] + path, data, {"Authorization": "Bearer " + access_token(refresh=True)})
