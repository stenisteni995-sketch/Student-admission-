"""Database, deterministic admission rules and authorised backend tools."""
import os, sqlite3, io
from werkzeug.security import generate_password_hash
DB = os.getenv("DB_PATH", "sams.db")
URL = os.getenv("DATABASE_URL")  # set for PostgreSQL (Neon)
if os.getenv("RENDER") and not URL:
    raise RuntimeError("Set DATABASE_URL: Render's free disk is erased on restart.")
if URL:
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    pool = ConnectionPool(URL, min_size=1, max_size=4, open=True, check=ConnectionPool.check_connection,
                          kwargs={"row_factory": dict_row, "prepare_threshold": None})
DOCS = ("marksheet", "id_proof")
FIELDS = ("full_name", "course_id", "percentage", "maths", "dob")

def q(sql, *a, one=False):
    if URL:
        with pool.connection() as c:
            cur = c.execute(sql.replace("?", "%s"), a or None)
            rows = cur.fetchall() if cur.description else None
    else:
        c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
        with c:
            cur = c.execute(sql, a)
            rows = [dict(r) for r in cur.fetchall()] if cur.description else None
        c.close()
    if rows is None: return None
    return (rows[0] if rows else None) if one else rows

def init():
    schema = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, password TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, name TEXT UNIQUE, department TEXT, fee INT, min_pct REAL, min_maths REAL, last_date TEXT);
CREATE TABLE IF NOT EXISTS applications(id INTEGER PRIMARY KEY, user_id INT UNIQUE, full_name TEXT, course_id INT, percentage REAL, maths REAL, dob TEXT, status TEXT DEFAULT 'draft');
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY, user_id INT, kind TEXT, filename TEXT, data BLOB, result TEXT, note TEXT, UNIQUE(user_id,kind));
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY, app_id INT, admin_id INT, action TEXT, remark TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INT, message TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, user_id INT, role TEXT, agent TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, user_id INT, agent TEXT, event TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)"""
    if URL:
        for old, new in (("INTEGER PRIMARY KEY", "SERIAL PRIMARY KEY"), ("BLOB", "BYTEA"), ("REAL", "DOUBLE PRECISION")):
            schema = schema.replace(old, new)
    for statement in schema.split(";"): q(statement)
    if not q("SELECT 1 FROM courses"):
        for row in [("B.Tech AI & DS","AI",120000,60,60,"2027-06-30"), ("B.Tech CSE","Computing",125000,65,60,"2027-06-30"), ("BBA","Management",70000,50,0,"2027-07-15")]:
            q("INSERT INTO courses(name,department,fee,min_pct,min_maths,last_date) VALUES(?,?,?,?,?,?)", *row)
    pw = os.getenv("ADMIN_PASSWORD")
    if pw and not q("SELECT 1 FROM users WHERE role='admin'"):
        q("INSERT INTO users(email,password,role) VALUES(?,?,'admin')", os.getenv("ADMIN_EMAIL","admin@college.test"), generate_password_hash(pw))

def log(uid, agent, event): q("INSERT INTO logs(user_id,agent,event) VALUES(?,?,?)", uid, agent, event)
def notify_student(uid, msg): q("INSERT INTO notifications(user_id,message) VALUES(?,?)", uid, msg)

# Every student tool takes the logged-in user's id, never an id from chat text.
def get_course_information(uid): return q("SELECT * FROM courses")
def get_application_status(uid): return q("SELECT * FROM applications WHERE user_id=?", uid, one=True)
def retrieve_student_documents(uid): return q("SELECT kind,filename,result,note FROM documents WHERE user_id=?", uid)
def retrieve_admin_decision(uid):
    return q("SELECT d.action,d.remark,d.at FROM decisions d JOIN applications a ON a.id=d.app_id WHERE a.user_id=? ORDER BY d.id DESC", uid, one=True)

def check_student_eligibility(uid, course_id=None, percentage=None, maths=None):
    app = get_application_status(uid) or {}
    course_id, percentage, maths = (x if x is not None else app.get(k) for x, k in ((course_id,"course_id"),(percentage,"percentage"),(maths,"maths")))
    c = q("SELECT * FROM courses WHERE id=?", course_id, one=True)
    if not c or percentage is None or maths is None: return None
    reasons = [f"{label} {got:g}% {'meets' if got >= need else 'is below'} the minimum {need:g}%"
               for label, got, need in (("Aggregate", percentage, c["min_pct"]), ("Maths", maths, c["min_maths"]))]
    return {"course": c["name"], "eligible": percentage >= c["min_pct"] and maths >= c["min_maths"], "reasons": reasons}

def missing_items(uid):
    app = get_application_status(uid) or {}
    have = {d["kind"] for d in retrieve_student_documents(uid)}
    return [f for f in FIELDS if app.get(f) in (None, "")] + [d for d in DOCS if d not in have]

def verify_document(uid, filename, data):
    """Returns (result, note). Flags for a human; never declares fraud."""
    ext = filename.lower().rsplit(".", 1)[-1]
    magic = {"pdf": b"%PDF", "png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff"}
    if ext not in (*magic, "txt") or (ext in magic and not data.startswith(magic[ext])):
        raise ValueError("Upload a real PDF, PNG, JPG or TXT file.")
    try:
        if ext == "txt": text = data.decode()
        elif ext == "pdf":
            from pypdf import PdfReader
            text = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
        else:
            from PIL import Image
            import pytesseract
            text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
    except Exception:
        text = ""
    if not text.strip(): return "needs_review", "Text could not be read; an administrator must check it."
    name = (get_application_status(uid) or {}).get("full_name") or ""
    if not name or name.lower() not in " ".join(text.lower().split()):
        return "needs_review", "Name in the application was not found in the document."
    return "name_matched", "Name matches. Other details still need administrator review."
