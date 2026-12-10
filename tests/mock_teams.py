"""A small stand-in for Microsoft Teams: the parts of Graph, the login endpoint and a Workflows
webhook that the teams_bridge package uses. Runs in a thread on a free local port.

    mock = MockTeams().start()
    mock.url           # base URL; Graph is mock.url + "/v1.0", login mock.url + "/login"
    mock.reply(thread_name, "text")   # you, replying in a session's thread from your phone
    mock.thread(thread_name)          # all messages of that thread, oldest first
    mock.stop()

It can also run on its own, for trying the bridge or Claude Code by hand:
    python3 tests/mock_teams.py PORT
    POST /_say {"text": "/away"}                       a new post from you
    POST /_reply {"thread": "cc-XXXXXXXX", "text": T}  your reply in a session's thread
    GET /_threads                                      everything posted
"""
import base64, json, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

OWNER = "00000000-0000-0000-0000-00000000cafe"   # "you": the account the bridge logged in as
TEAM, CHANNEL = "team-1", "19:chan-1@thread.tacv2"


def fake_token(oid=OWNER):
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
    return "%s.%s.sig" % (part({"alg": "none"}), part({"oid": oid}))


class MockTeams:
    def __init__(self):
        self.roots = []          # newest last; each {"id", "from", "body", "attachments", "replies"}
        self.lock = threading.Lock()
        self.last_id = 0
        self.webhook_fails = False
        self.webhook_threads = True   # False: a plain "post to channel" flow that ignores "thread"
        self.requests = []
        self.refreshes = 0
        self.throttle = 0              # answer this many channel reads with 429 Too Many Requests
        self.pending = 0               # device code login: answer "authorization_pending" this many times
        self.login_error = None        # device code login: the error its token step ends with, e.g. expired_token
        self.login_page = False        # the login answers 502 with a proxy's HTML page, not JSON
        self.graph_error = None        # every Graph call answers this HTTP status
        self.unauthorized = 0          # answer this many Graph calls with 401 (a token Graph no longer takes)

    # -------------------------------------------------- test helpers
    def start(self, port=0):
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                mock.handle(self, "GET")

            def do_POST(self):
                mock.handle(self, "POST")

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def new_id(self):
        # like Teams: the id is the creation time in milliseconds
        self.last_id = max(self.last_id + 1, int(time.time() * 1000))
        return str(self.last_id)

    def message(self, text, user=None, app=None, html=False, card=None):
        frm = {"user": {"id": user, "displayName": "You"}} if user else {"application": {"displayName": app}}
        att = [{"contentType": "application/vnd.microsoft.card.adaptive", "content": json.dumps(card)}] if card else []
        body = '<attachment id="1"></attachment>' if card else text
        return {"id": self.new_id(), "from": frm, "attachments": att, "deletedDateTime": None, "reactions": [],
                "body": {"contentType": "html" if html or card else "text", "content": body}}

    def find_root(self, key):
        """The newest post carrying key (what a Workflows "reply in thread" flow looks for)."""
        return next((r for r in reversed(self.roots) if key in self.blob(r)), None)

    @staticmethod
    def blob(m):
        return m["body"]["content"] + "".join(a["content"] for a in m["attachments"])

    def reply(self, key, text, user=OWNER):
        """You, replying in the newest post of a session's thread."""
        with self.lock:
            root = self.find_root(key)
            assert root, "no thread " + key
            root["replies"].append(self.message(text, user=user))

    def say(self, text, user=OWNER):
        """You, starting a new post in the channel (e.g. /away from the phone)."""
        with self.lock:
            self.roots.append(dict(self.message(text, user=user), replies=[]))

    def reads(self):
        """How many times the channel was read."""
        return sum(1 for m, p in self.requests if m == "GET" and p.endswith("/messages"))

    def thread(self, key):
        """All messages of a session, oldest first."""
        with self.lock:
            return [m for r in self.roots if key in self.blob(r) for m in [r] + r["replies"]]

    def texts(self, key):
        """Readable text of each message of a session."""
        out = []
        for m in self.thread(key):
            if m["attachments"]:
                out.append(card_text(json.loads(m["attachments"][0]["content"])))
            else:
                out.append(re.sub(r"<[^>]+>", "\n", m["body"]["content"]).strip())
        return out

    def flood(self, n):
        """n unrelated new posts, pushing older threads out of the recent ones."""
        with self.lock:
            for i in range(n):
                self.roots.append(dict(self.message("noise %d" % i, app="Other"), replies=[]))

    # -------------------------------------------------- HTTP
    def handle(self, h, method):
        u = urlparse(h.path)
        n = int(h.headers.get("Content-Length") or 0)
        raw = h.rfile.read(n) if n else b""
        self.requests.append((method, u.path))
        try:
            code, out = self.route(method, u.path, parse_qs(u.query), raw, h.headers)
        except Exception as e:  # noqa: BLE001
            code, out = 500, {"error": repr(e)}
        data = b"" if out is None else out if isinstance(out, bytes) else json.dumps(out).encode()  # (204: no body)
        h.send_response(code)
        if code == 429:
            h.send_header("Retry-After", "1")
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def route(self, method, path, q, raw, headers):
        if path.startswith("/login/") and self.login_page:
            return 502, b"<html><body>Bad gateway (proxy)</body></html>"
        if path.startswith("/login/") and path.endswith("/devicecode"):
            if "client_id=bad" in raw.decode():
                return 400, {"error": "unauthorized_client", "error_description": "AADSTS700016: no such app"}
            return 200, {"device_code": "dc-1", "user_code": "ABCD", "interval": 0,
                         "message": "To sign in, open https://microsoft.com/devicelogin and enter ABCD."}
        if path.startswith("/login/") and path.endswith("/token") and "device_code=dc-1" in raw.decode():
            if self.pending > 0:
                self.pending -= 1
                return 400, {"error": "authorization_pending", "error_description": "waiting for you"}
            if self.login_error:
                return 400, {"error": self.login_error, "error_description": "AADSTS70020: the code expired"}
            return 200, {"access_token": fake_token(), "refresh_token": "r-new", "expires_in": 3600}
        if path.startswith("/login/") and path.endswith("/token"):
            scopes = parse_qs(raw.decode()).get("scope", [""])[0].split()
            if any(x.endswith("Channel.ReadBasic.All") for x in scopes):  # like a tenant that did not grant it
                return 400, {"error": "invalid_grant", "error_description": "AADSTS65001: not consented"}
            if "refresh_token=revoked" in raw.decode():  # e.g. not used for 90 days
                return 400, {"error": "invalid_grant", "error_description": "AADSTS700082: the refresh token expired"}
            self.refreshes += 1
            return 200, {"access_token": fake_token(), "refresh_token": "r2", "expires_in": 3600}
        if path == "/webhook" and method == "POST":
            if self.webhook_fails:
                return 502, {"error": "flow failed"}
            payload = json.loads(raw)
            card = payload["attachments"][0]["content"]
            with self.lock:
                m = self.message("", app="Workflows", card=card)
                # like the flow of docs/teams-workflow.md: no "thread" (or none found): a new post
                root = self.find_root(payload["thread"]) if self.webhook_threads and payload.get("thread") else None
                (root["replies"] if root else self.roots).append(m if root else dict(m, replies=[]))
            return 202, {}
        if path == "/_reply" and method == "POST":  # for trying things by hand
            d = json.loads(raw)
            self.reply(d["thread"], d["text"])
            return 200, {}
        if path == "/_say" and method == "POST":  # a new post from you, e.g. /away
            self.say(json.loads(raw)["text"])
            return 200, {}
        if path == "/_threads":
            return 200, {"threads": [self.texts_of_root(r) for r in self.roots]}
        if not headers.get("Authorization", "").startswith("Bearer "):
            return 401, {"error": "no token"}
        if self.graph_error:
            return self.graph_error, {"error": {"code": "Forbidden"}}
        if self.unauthorized > 0:
            self.unauthorized -= 1
            return 401, {"error": {"code": "InvalidAuthenticationToken"}}
        if path == "/v1.0/me/joinedTeams":
            return 200, {"value": [{"id": TEAM, "displayName": "Team One"}]}
        if path == "/v1.0/teams/%s/channels" % TEAM:
            return 200, {"value": [{"id": CHANNEL, "displayName": "bridge", "membershipType": "private"}]}
        base = "/v1.0/teams/%s/channels/%s/messages" % (TEAM, CHANNEL)
        if not path.startswith(base):
            return 404, {"error": "unknown path " + path}
        rest = path[len(base):].strip("/").split("/") if path != base else []
        with self.lock:
            if not rest and method == "GET" and self.throttle > 0:
                self.throttle -= 1
                return 429, {"error": {"code": "TooManyRequests"}}
            if not rest and method == "GET":
                top = int(q.get("$top", ["20"])[0])
                return 200, {"value": [dict(r, replies=list(r["replies"])) for r in reversed(self.roots)][:top]}
            data = json.loads(raw) if raw else {}
            body = data.get("body", {})
            if not rest and method == "POST":
                m = self.message(body["content"], user=OWNER, html=body.get("contentType") == "html")
                self.roots.append(dict(m, replies=[]))
                return 201, m
            root = next((r for r in self.roots if r["id"] == rest[0]), None)
            if not root:
                return 404, {"error": "no message " + rest[0]}
            if rest[-1] == "setReaction" and method == "POST":
                # like Graph: the root (messages/ID) or a reply (messages/ID/replies/ID), answering 204
                target = root if len(rest) == 2 else next((m for m in root["replies"] if rest[1:3] == ["replies", m["id"]]), None)
                if not target or len(rest) not in (2, 4):
                    return 404, {"error": "no message " + "/".join(rest)}
                target["reactions"].append({"reactionType": data["reactionType"], "user": {"user": {"id": OWNER}}})
                return 204, None
            if rest[1:] == ["replies"] and method == "GET":
                return 200, {"value": list(reversed(root["replies"]))[:int(q.get("$top", ["50"])[0])]}
            if rest[1:] == ["replies"] and method == "POST":
                card = json.loads(data["attachments"][0]["content"]) if data.get("attachments") else None
                m = dict(self.message(body["content"], user=OWNER, html=body.get("contentType") == "html", card=card),
                         replyToId=root["id"])  # (like Graph: a reply names its post)
                root["replies"].append(m)
                return 201, m
        return 404, {"error": "unknown path " + path}

    def texts_of_root(self, r):
        return [m["body"]["content"] if not m["attachments"] else
                card_text(json.loads(m["attachments"][0]["content"]))
                for m in [r] + r["replies"]]


def card_text(card):
    """The text of an adaptive card's blocks, also inside containers."""
    def blocks(items):
        for b in items:
            yield from blocks(b["items"]) if "items" in b else [b.get("text", "")]
    return "\n".join(blocks(card["body"]))


def configure(config_dir, state_dir, url, webhook=True, poll=0.05, idle_poll=None):
    """Write a bridge config and a login token pointing at a mock at url."""
    import os
    os.makedirs(config_dir, exist_ok=True)
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(config_dir, "config.json"), "w") as f:
        json.dump({"graph": url + "/v1.0", "login": url + "/login", "team": TEAM, "channel": CHANNEL,
                   "webhook": url + "/webhook" if webhook else "", "poll_seconds": poll,
                   "idle_poll_seconds": poll if idle_poll is None else idle_poll,
                   "max_idle_poll_seconds": 0,  # tests: no slowing down, unless a test says otherwise
                   "away_after_minutes": 0}, f)  # tests: a waiting session posts at once, unless a test says otherwise
    with open(os.path.join(state_dir, "token.json"), "w") as f:
        json.dump({"access_token": fake_token(), "refresh_token": "r1", "expires_at": time.time() + 86400}, f)


if __name__ == "__main__":
    m = MockTeams().start(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    print("mock Teams at", m.url, flush=True)
    threading.Event().wait()
