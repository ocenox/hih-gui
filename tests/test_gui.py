"""The interface over real HTTP against a temporary project."""

from __future__ import annotations

import http.client
import json
import threading

import pytest
from hih_core.store import LocalStore

from hih_gui import __version__, auth
from hih_gui import main as cli
from hih_gui.server import STATIC, Server
from hih_gui.service import Service

HUMAN = {"kind": "human", "name": "t"}
AGENT = {"kind": "coding_agent", "name": "c"}
PASSWORD = "secret"
PUBLIC = "https://hih.example.com"
FIELDS = {
    "base_commit": "abc1234",
    "acceptance_criteria": [{"id": "AC-1", "pattern": "ubiquitous", "text": "The system shall greet: Grüße"}],
    "falsification_criteria": [{"id": "F-1", "text": "No greeting."}],
    "applied_decisions": [{"adr": "ADR-0001", "reason": "Greeting"}],
    "open_questions": [{"id": "Q-1", "text": "How to greet? Grüße, 你好", "resolved": False}],
}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr("hih_gui.server.time.sleep", lambda s: None)


@pytest.fixture
def store(tmp_path):
    s, _ = LocalStore.init(tmp_path / "demo", name="demo")
    s.create_adr("Grüße")
    s.new_hih("Greeting ß", "What", "Why", HUMAN, fields=FIELDS)
    return s


class Client:
    def __init__(self, port: int):
        self.port, self.cookie, self.token = port, None, ""

    def raw(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        base = {"Cookie": self.cookie} if self.cookie else {}
        c.request(method, path, body, {**base, **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def __call__(self, path, data=None, status=200):
        body = None if data is None else json.dumps(data)
        headers = {} if data is None else {"Content-Type": "application/json"}
        r, raw = self.raw("GET" if data is None else "POST", f"/api/{path}", body, headers)
        assert r.status == status, raw.decode()
        if r.getheader("Set-Cookie"):
            assert "HttpOnly" in r.getheader("Set-Cookie") and "SameSite=Strict" in r.getheader("Set-Cookie")
            self.cookie = r.getheader("Set-Cookie").partition(";")[0]
        return json.loads(raw)


@pytest.fixture
def anonymous(store):
    server = Server(("127.0.0.1", 0), Service([store.root], "René"), PUBLIC)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()
    client = Client(server.server_address[1])
    client.token = server.sessions.token
    yield client
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.fixture
def api(anonymous):
    anonymous("login", {"token": anonymous.token})
    return anonymous


def test_login(anonymous):
    api = anonymous
    assert api("session") == {"signed_in": False, "has_password": False, "version": __version__}
    for path, data in (("state", None), ("hih/0/HIH-aaaaaa", None), ("do/adr_status", {}), ("logout", {})):
        api(path, data, status=401)
    for data in ({}, {"token": ""}, {"token": "wrong-ü"}, {"password": ""}, {"password": PASSWORD}):
        api("login", data, status=403)
    assert not auth.has_password()
    api("login", {"token": api.token})
    assert api("state")["user"] == "René"
    api("logout", {})
    api("state", status=401)


def test_password_replaces_link(anonymous):
    api = anonymous
    auth.set_password(PASSWORD)
    assert auth.password_path().stat().st_mode & 0o777 == 0o600
    assert PASSWORD not in auth.password_path().read_text()
    api("login", {"token": api.token}, status=403)
    api("login", {"password": "wrong"}, status=403)
    api("login", {"password": PASSWORD})
    api("state")
    auth.set_password("")
    assert not auth.has_password()
    api("login", {"password": ""}, status=403)
    api("login", {"token": api.token})


def test_public_address(anonymous):
    body = json.dumps({"token": anonymous.token})
    for host in ("hih.example.com", "localhost:8790"):  # proxy keeps or rewrites Host
        headers = {"Content-Type": "application/json", "Host": host, "Origin": PUBLIC}
        r, _ = anonymous.raw("POST", "/api/login", body, headers)
        assert r.status == 200 and "Secure" in r.getheader("Set-Cookie")
    for origin in ("http://hih.example.com:81", "https://example.com", "null"):
        headers = {"Content-Type": "application/json", "Host": "hih.example.com", "Origin": origin}
        assert anonymous.raw("POST", "/api/login", body, headers)[0].status == 403


def test_foreign_requests(api):
    assert api.raw("GET", "/api/state", headers={"Host": "evil.example"})[0].status == 403
    headers = {"Content-Type": "application/json", "Origin": "http://evil.example"}
    assert api.raw("POST", "/api/logout", "{}", headers)[0].status == 403
    assert api.raw("POST", "/api/logout", "{}", {"Content-Type": "text/plain"})[0].status == 415
    assert api.raw("POST", "/api/logout", "[]", {"Content-Type": "application/json"})[0].status == 400
    assert (
        api.raw("POST", "/api/logout", None, {"Content-Type": "application/json", "Content-Length": "-1"})[0].status
        == 413
    )


def test_specification(anonymous):
    r, _ = anonymous.raw("GET", "/docs/0")
    assert (r.status, r.getheader("Location")) == (303, "/")
    anonymous("login", {"token": anonymous.token})
    r, data = anonymous.raw("GET", "/docs/0")
    assert r.status == 200 and "Greeting ß" in data.decode()
    policy = r.getheader("Content-Security-Policy")
    assert "unsafe" not in policy and "frame-ancestors 'none'" in policy
    assert anonymous.raw("GET", "/docs/1")[0].status == 404


def test_static(anonymous):
    for path in ("/", "/app.js", "/app.css", "/icons.js", "/markdown.js", "/logo.webp"):
        r, body = anonymous.raw("GET", path)
        assert r.status == 200 and body and "script-src 'self'" in r.getheader("Content-Security-Policy")
    for path in ("/../auth.py", "/..%2fauth.py", "/nope", "/fonts"):
        assert anonymous.raw("GET", path)[0].status == 404
    # nothing is loaded from other servers
    for file in STATIC.glob("*.*"):
        if file.suffix in (".html", ".css", ".js"):
            assert "//" not in file.read_text("utf-8").replace("https?:\\/\\/", "").replace("// ", "")


def test_whole_way(api, store):
    (project,) = api("state")["projects"]
    hid = project["hihs"][0]["id"]
    assert [t["kind"] for t in project["tasks"]] == ["adr", "question"]

    hih = api(f"hih/0/{hid}")
    done = {"project": 0, "id": hid, "rev": hih["rev"], "question": "Q-1", "answer": "Friendly"}
    after = api("do/hih_question", done)
    api("do/hih_question", done, status=409)  # state has moved on
    after = api("do/hih_status", {"project": 0, "id": hid, "rev": after["rev"], "transition": "submit"})
    verify = {"project": 0, "id": hid, "transition": "verify"}
    assert after["options"][1]["blockers"] == []  # the proposed ADR does not block the approval

    adr = api("adr/0/ADR-0001")
    accepted = api("do/adr_status", {"project": 0, "id": "ADR-0001", "rev": adr["rev"], "status": "accepted"})
    assert accepted["front"]["status"] == "accepted" and accepted["used_by"][0]["id"] == hid
    rev = api(f"hih/0/{hid}")["rev"]
    api("do/hih_status", {**verify, "transition": "reject", "rev": rev, "reason": " "}, status=400)
    after = api("do/hih_status", {**verify, "rev": rev, "reason": ""})  # optional for an approval
    assert "reason" not in after["thread"][-1]["verification"]
    assert after["status"] == "verified" and not after["editable"] and after["options"] == []
    assert after["log"][-1]["actor"] == {"kind": "human", "name": "René"}

    store.message(hid, {"type": "question", "author": AGENT, "body": "Loud?"})
    assert [t["kind"] for t in api("state")["projects"][0]["tasks"]] == ["check", "message"]
    store.adr_checked(["ADR-0001"])
    after = api(f"hih/0/{hid}")
    assert after["blocked"] and after["thread"][-1]["waiting"]
    reply = {"project": 0, "id": hid, "rev": after["rev"], "in_reply_to": after["thread"][-1]["id"], "body": "Quietly"}
    assert not api("do/hih_message", reply)["blocked"]
    assert api("state")["projects"][0]["tasks"] == []
    assert store.validate_all() == []


def test_approve_a_draft_directly(api, store):
    hid = store.hih_ids()[0]
    approve = {"project": 0, "id": hid, "transition": "verify", "rev": api(f"hih/0/{hid}")["rev"]}
    assert "Open questions: Q-1" in api("do/hih_status", approve, status=400)["error"]
    assert store.load_hih(hid)["status"] == "draft"
    store.update_hih(hid, {"open_questions": None}, HUMAN)
    store.accept_adrs(["ADR-0001"])
    assert [t["label"] for t in api("state")["projects"][0]["tasks"]] == ["Check new ADR", "Approve HIH"]
    after = api("do/hih_status", {**approve, "rev": api(f"hih/0/{hid}")["rev"]})
    assert after["status"] == "verified"
    assert [e["transition"] for e in after["log"][-2:]] == ["submit", "verify"]


def test_edit(api, store):
    adr = api("adr/0/ADR-0001")
    edited = {"project": 0, "id": "ADR-0001", "rev": adr["rev"], "title": "New: ü", "body": "## Context\n\n<b>x</b>"}
    after = api("do/adr_text", edited)
    assert (after["front"]["title"], after["body"]) == ("New: ü", "## Context\n\n<b>x</b>")
    hid = store.hih_ids()[0]

    def section(key, text, status=200):
        rev = api(f"hih/0/{hid}")["rev"]
        return api("do/hih_section", {"project": 0, "id": hid, "rev": rev, "key": key, "yaml": text}, status)

    section("title", "New title: with a colon")
    section("assumptions", "- one\n- two\n")
    doc = store.load_hih(hid)
    assert (doc["title"], doc["assumptions"], doc["version"]) == ("New title: with a colon", ["one", "two"], 3)
    for key, text in (("status", "verified"), ("assumptions", "a: ["), ("requirement", "x"), ("title", " ")):
        section(key, text, 400)
    assert store.load_hih(hid) == doc


def test_revision_of_an_accepted_adr(api, store):
    store.accept_adrs(["ADR-0001"])

    def do(action, **data):
        return api(f"do/{action}", {"project": 0, "id": "ADR-0001", "rev": api("adr/0/ADR-0001")["rev"], **data})

    before = api("adr/0/ADR-0001")
    assert before["revision"] is None and "proposed" not in before["statuses"]
    after = do("adr_text", title="New", body="New text")
    assert (after["front"], after["body"]) == (before["front"], before["body"])
    assert (after["revision"]["title"], after["revision"]["body"]) == ("New", "New text")
    after = do("adr_reject")
    assert after["revision"] is None and after["body"] == before["body"]
    do("adr_text", title="New", body="New text")
    after = do("adr_status", status="accepted")
    assert (after["front"]["title"], after["front"]["status"], after["body"]) == ("New", "accepted", "New text")
    assert after["revision"] is None


def test_bad_references(api):
    api("hih/0/HIH-aaaaaa", status=400)
    api("adr/0/ADR-0099", status=404)
    api("adr/7/ADR-0001", status=404)
    api("do/nope", {}, status=404)
    api("do/adr_status", {"project": True, "id": "ADR-0001"}, status=404)


def test_broken_project_is_reported(api, store):
    store.config_path.write_text("a: [\n")
    (project,) = api("state")["projects"]
    assert project["error"] and project["tasks"] == []


def test_command_line(tmp_path, capsys, monkeypatch):
    assert cli.main([str(tmp_path)]) == 3
    LocalStore.init(tmp_path / "p")
    for url in ("hih.example.com", "ftp://x", "https://x/path", "https://x:y", "https://u@x", "https://x/#a", ""):
        assert cli.main([str(tmp_path / "p"), "--public-url", url]) == 3
    assert cli._origin("HTTPS://Hih.Example.com:443/") == PUBLIC
    assert cli._origin("http://x:8080") == "http://x:8080"
    monkeypatch.setenv("SSH_CONNECTION", "10.0.0.1 1 10.0.0.2 22")

    def interrupt(self):
        raise KeyboardInterrupt

    monkeypatch.setattr(Server, "serve_forever", interrupt)
    assert cli.main([str(tmp_path / "p"), "--port", "0"]) == 0
    out = capsys.readouterr().out
    assert "ssh -L" in out and "@10.0.0.2" in out and out.count("/#token=") == 2
    assert cli.main([str(tmp_path / "p"), "--port", "0", "--public-url", PUBLIC, "--no-browser"]) == 0
    out = capsys.readouterr().out
    assert f"{PUBLIC}/#token=" in out and "ssh" not in out
    auth.set_password(PASSWORD)
    assert cli.main([str(tmp_path / "p"), "--port", "0"]) == 0
    out = capsys.readouterr().out
    assert "token" not in out and "password" in out
