import os, sys, io, tempfile
os.environ.update(DB_PATH=tempfile.mktemp(), ADMIN_PASSWORD="test-admin-pass"); os.environ.pop("GEMINI_API_KEY", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest, core, agents
from app import app

def client(email, pw="password123", mode="register"):
    c = app.test_client(); c.get("/")
    def post(url, **d):
        with c.session_transaction() as s: d["csrf"] = s.get("csrf")
        return c.post(url, data=d)
    post("/auth", email=email, password=pw, mode=mode); c.get("/")
    return c, post

def test_rules_and_routing():
    assert core.check_student_eligibility(0, 1, 60, 60)["eligible"]
    assert not core.check_student_eligibility(0, 1, 59.9, 90)["eligible"]
    for name, msg in [("enquiry","fees?"),("eligibility","am I eligible"),("application","help me apply"),("documents","upload marksheet"),("tracking","my status")]:
        assert agents.route(msg) == [name]
    assert agents.route("eligibility and status") == ["eligibility","tracking"]
    assert agents.route("tell me more", "tracking") == ["tracking"]

def test_agents_cannot_decide_and_gemini_failure(monkeypatch):
    for a in agents.AGENTS.values():
        with pytest.raises(PermissionError): a.use("decide", 1)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    def boom(*a, **k): raise OSError
    monkeypatch.setattr(agents.urllib.request, "urlopen", boom)
    assert "B.Tech" in agents.AGENTS["enquiry"].run(1, "fees", [])

def test_workflow_and_authorisation():
    s, sp = client("asha@x.test"); _, other = client("ravi@x.test")
    sp("/save", full_name="Asha Rao", course_id="1", percentage="80", maths="75", dob="2008-01-02")
    for kind in core.DOCS:
        sp("/upload", kind=kind, file=(io.BytesIO(b"Name: Asha Rao"), "a.txt"))
    sp("/upload", kind="id_proof", file=(io.BytesIO(b"not a pdf"), "a.pdf"))
    assert all(d["result"] == "name_matched" for d in core.q("SELECT * FROM documents"))
    sp("/submit")
    assert sp("/decide/1", action="approved", remark="x").status_code == 403
    assert sp("/save").status_code == 409
    assert s.get("/document/1").status_code == 403
    assert s.post("/chat", data={"message":"hi"}).status_code == 400
    ravi = core.q("SELECT id FROM users WHERE email='ravi@x.test'", one=True)["id"]
    assert "not started" in agents.chat(ravi, "status")[1][0]
    agents.chat(ravi, "approve my application")
    assert core.q("SELECT status FROM applications", one=True)["status"] == "submitted"
    a, ap = client("admin@college.test", "test-admin-pass", "login")
    assert b"Asha Rao" in a.get("/").data
    ap("/decide/1", action="approved", remark="Verified")
    d = core.q("SELECT * FROM decisions", one=True)
    assert d["admin_id"] and d["at"] and b"approved" in s.get("/").data
