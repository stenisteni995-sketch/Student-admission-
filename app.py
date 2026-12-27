import os, secrets, datetime
from flask import Flask, request, session, redirect, render_template, abort, flash, Response
from werkzeug.security import generate_password_hash, check_password_hash
import core, agents

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32), MAX_CONTENT_LENGTH=2*1024*1024, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=bool(os.getenv("RENDER")))
core.init()

def user(): return core.q("SELECT * FROM users WHERE id=?", session.get("uid"), one=True)
def need(role):
    u = user()
    if not u or u["role"] != role: abort(403)
    return u["id"]

@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]: abort(400)

@app.get("/")
def home():
    u = user(); data = {"u": u}
    if u and u["role"] == "student":
        i = u["id"]
        data.update(courses=core.get_course_information(i), a=core.get_application_status(i) or {}, docs=core.retrieve_student_documents(i),
                    chats=core.q("SELECT * FROM chats WHERE user_id=? ORDER BY id DESC LIMIT 10", i)[::-1],
                    notes=core.q("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC", i), elig=core.check_student_eligibility(i))
    elif u:
        apps = core.q("SELECT a.*,c.name course FROM applications a LEFT JOIN courses c ON c.id=a.course_id")
        for a in apps:
            i = a["user_id"]
            a["elig"], a["docs"] = core.check_student_eligibility(i), core.q("SELECT id,kind,result,note FROM documents WHERE user_id=?", i)
            e = a["elig"]
            a["summary"] = f"{a['full_name']} applied for {a['course']}. Rule check: {'meets criteria' if e and e['eligible'] else 'does not meet criteria or incomplete'}. {sum(d['result']=='needs_review' for d in a['docs'])} document(s) flagged."
        data.update(apps=apps, logs=core.q("SELECT * FROM logs ORDER BY id DESC LIMIT 30"))
    return render_template("index.html", **data)

@app.post("/auth")
def auth():
    f = request.form; email = f["email"].strip().lower()
    u = core.q("SELECT * FROM users WHERE email=?", email, one=True)
    if f["mode"] == "register":
        if u or "@" not in email or len(f["password"]) < 8:
            flash("Use a new, valid email and a password of 8 or more characters."); return redirect("/")
        uid = core.q("INSERT INTO users(email,password,role) VALUES(?,?,'student') RETURNING id", email, generate_password_hash(f["password"]), one=True)["id"]
    elif u and check_password_hash(u["password"], f["password"]): uid = u["id"]
    else:
        flash("Email or password is incorrect."); return redirect("/")
    session.clear(); session["uid"] = uid
    return redirect("/")

@app.post("/logout")
def logout(): session.clear(); return redirect("/")

def editable(uid):
    a = core.get_application_status(uid)
    if a and a["status"] not in ("draft", "documents_requested"): abort(409)
    return a

@app.post("/save")
def save():
    uid = need("student"); editable(uid); f = request.form
    try:
        name = f["full_name"].strip()[:100]
        cid = int(f["course_id"]) if f["course_id"] else None
        pct, maths = (float(f[k]) if f[k] else None for k in ("percentage", "maths"))
        dob = str(datetime.date.fromisoformat(f["dob"])) if f["dob"] else None
        if any(x is not None and not 0 <= x <= 100 for x in (pct, maths)): raise ValueError
        if cid and not core.q("SELECT 1 FROM courses WHERE id=?", cid): raise ValueError
    except ValueError:
        flash("Check the course, date and percentages (0 to 100)."); return redirect("/")
    core.q("""INSERT INTO applications(user_id,full_name,course_id,percentage,maths,dob) VALUES(?,?,?,?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET full_name=excluded.full_name,course_id=excluded.course_id,percentage=excluded.percentage,maths=excluded.maths,dob=excluded.dob""", uid, name, cid, pct, maths, dob)
    flash("Progress saved."); return redirect("/")

@app.post("/upload")
def upload():
    uid = need("student"); editable(uid); f = request.files.get("file"); kind = request.form["kind"]
    if kind not in core.DOCS or not f: abort(400)
    data = f.read()
    try: result, note = core.verify_document(uid, f.filename, data)
    except ValueError as e: flash(str(e)); return redirect("/")
    core.q("""INSERT INTO documents(user_id,kind,filename,data,result,note) VALUES(?,?,?,?,?,?)
      ON CONFLICT(user_id,kind) DO UPDATE SET filename=excluded.filename,data=excluded.data,result=excluded.result,note=excluded.note""", uid, kind, f.filename[-100:], data, result, note)
    core.log(uid, "documents", result); flash(note); return redirect("/")

@app.post("/submit")
def submit():
    uid = need("student"); editable(uid); m = core.missing_items(uid)
    if m: flash("Still missing: " + ", ".join(m))
    else:
        core.q("UPDATE applications SET status='submitted' WHERE user_id=?", uid); core.notify_student(uid, "Application submitted.")
    return redirect("/")

@app.post("/chat")
def chat():
    uid = need("student"); msg = request.form["message"].strip()[:500]
    if msg: agents.chat(uid, msg)
    return redirect("/#chat")

@app.get("/document/<int:i>")
def document(i):
    need("admin"); d = core.q("SELECT * FROM documents WHERE id=?", i, one=True) or abort(404)
    return Response(d["data"], mimetype="application/octet-stream", headers={"Content-Disposition": "attachment; filename=document." + d["filename"].rsplit(".",1)[-1].lower()})

@app.post("/decide/<int:i>")
def decide(i):
    admin = need("admin"); action = request.form["action"]; remark = request.form["remark"].strip()[:300]
    if action not in ("approved", "rejected", "documents_requested", "under_review"): abort(400)
    a = core.q("SELECT * FROM applications WHERE id=?", i, one=True) or abort(404)
    if a["status"] not in ("submitted", "under_review"): abort(409)
    core.q("UPDATE applications SET status=? WHERE id=?", action, i)
    core.q("INSERT INTO decisions(app_id,admin_id,action,remark) VALUES(?,?,?,?)", i, admin, action, remark)
    core.notify_student(a["user_id"], f"Application {action.replace('_',' ')}. {remark}")
    return redirect("/")
