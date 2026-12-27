"""Five agents and the orchestrator. No agent has a tool that can decide an application."""
import os, re, json, urllib.request
import core

def gemini(prompt):
    key = os.getenv("GEMINI_API_KEY")
    if not key: return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{os.getenv('GEMINI_MODEL','gemini-flash-latest')}:generateContent"
    req = urllib.request.Request(url, json.dumps({"contents":[{"parts":[{"text":prompt}]}]}).encode(),
                                 {"Content-Type":"application/json", "x-goog-api-key":key})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        core.log(None, "gemini", type(e).__name__); return None

class Agent:
    tools = ()
    def use(self, tool, uid, *a):
        if tool not in self.tools: raise PermissionError(tool)
        core.log(uid, self.name, tool)
        return getattr(core, tool)(uid, *a)

class Enquiry(Agent):
    name, tools = "enquiry", ("get_course_information",)
    def run(self, uid, msg, history):
        facts = "\n".join(f"{c['name']} ({c['department']}): fee Rs {c['fee']}/year, aggregate {c['min_pct']:g}%, maths {c['min_maths']:g}%, last date {c['last_date']}" for c in self.use("get_course_information", uid))
        facts += "\nProcedure: register, fill the form, upload marksheet and ID proof, submit, wait for administrator review."
        return gemini(f"Answer using only these facts. If they do not cover it, say to contact the admission office. Never promise admission.\nFACTS:\n{facts}\nHISTORY:{history}\nQUESTION:{msg}") or facts

class Eligibility(Agent):
    name, tools = "eligibility", ("check_student_eligibility",)
    def run(self, uid, msg, history):
        r = self.use("check_student_eligibility", uid)
        if not r: return "Save your course, aggregate % and maths % in the application form, then ask again."
        return f"Preliminary check for {r['course']}: {'meets' if r['eligible'] else 'does not meet'} the criteria. " + "; ".join(r["reasons"]) + ". Only an administrator decides admission."

class Application(Agent):
    name, tools = "application", ("missing_items", "get_application_status")
    def run(self, uid, msg, history):
        m = self.use("missing_items", uid)
        if m: return f"Next step: add {m[0].replace('_',' ')}. Still missing: {', '.join(m).replace('_',' ')}."
        a = self.use("get_application_status", uid)
        return "Everything is filled in. Press Submit application." if a["status"] in ("draft","documents_requested") else "Your application is already submitted."

class Documents(Agent):
    name, tools = "documents", ("retrieve_student_documents",)
    def run(self, uid, msg, history):
        d = self.use("retrieve_student_documents", uid)
        return "; ".join(f"{x['kind']}: {x['note']}" for x in d) or "No documents uploaded. Add your marksheet and ID proof."

class Tracking(Agent):
    name, tools = "tracking", ("get_application_status", "retrieve_admin_decision", "missing_items")
    def run(self, uid, msg, history):
        a = self.use("get_application_status", uid)
        if not a: return "You have not started an application."
        d, m = self.use("retrieve_admin_decision", uid), self.use("missing_items", uid)
        return f"Status: {a['status'].replace('_',' ')}." + (f" Administrator note: {d['remark']}" if d else "") + (f" Pending: {', '.join(m)}." if m else "")

AGENTS = {a.name: a for a in (Enquiry(), Eligibility(), Application(), Documents(), Tracking())}
INTENTS = {"enquiry": r"course|fee|department|last date|criteria|procedure",
           "eligibility": r"eligib|qualify|can i (join|get)",
           "application": r"apply|application form|fill|missing|next step",
           "documents": r"document|upload|marksheet|id proof|verif",
           "tracking": r"status|track|progress|approved|rejected"}

def route(msg, last=None):
    found = [n for n, p in INTENTS.items() if re.search(p, msg.lower())]
    if found: return found
    guess = (gemini(f"Reply with one word from {list(INTENTS)} for this message. Previous topic: {last}. Message: {msg}") or "").lower()
    return [guess if guess in AGENTS else last or "enquiry"]

def chat(uid, msg):
    past = core.q("SELECT role,agent,message FROM chats WHERE user_id=? ORDER BY id DESC LIMIT 6", uid)[::-1]
    names = route(msg, past[-1]["agent"].split(",")[-1] if past else None)
    replies = []
    for n in names:
        try: replies.append(AGENTS[n].run(uid, msg, [p["message"] for p in past]))
        except Exception as e:
            core.log(uid, n, f"error {type(e).__name__}"); replies.append(f"The {n} agent is unavailable. Please try again.")
    for role, text in (("you", msg), ("assistant", "\n".join(replies))):
        core.q("INSERT INTO chats(user_id,role,agent,message) VALUES(?,?,?,?)", uid, role, ",".join(names), text)
    return names, replies
