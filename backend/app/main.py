from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db, safety
from .db import DATA_DIR
from .sites import GROUPS, SITES
from .worker import worker

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
JOB_STATUSES = ["new", "approved", "skipped", "applying", "applied", "dry_run_ok",
                "needs_attention", "external", "already_applied", "failed", "applied_by_you"]
# jobs the bot tried but could not finish - shown on the "Apply yourself" page
MANUAL_STATUSES = ("needs_attention", "external", "failed")


@asynccontextmanager
async def lifespan(_):
    db.init()
    worker.start()
    db.log("Server started")
    yield
    worker.stop()


app = FastAPI(title="Job Auto-Apply", lifespan=lifespan)
# Only the local dev frontend may call the API.
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


def _site(site: str):
    if site not in SITES:
        raise HTTPException(404, f"Unknown site {site}")
    return site


# ---------------- settings ----------------
@app.get("/api/settings")
def get_settings():
    return config.all_settings()


class SettingsIn(BaseModel):
    profile: dict | None = None
    preferences: dict | None = None
    safety: dict | None = None


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    for key in ("profile", "preferences", "safety"):
        val = getattr(body, key)
        if val is not None:
            db.set_setting(key, val)
    db.log("Settings updated")
    return config.all_settings()


@app.post("/api/resume")
async def upload_resume(file: UploadFile):
    if not file.filename.lower().endswith((".pdf", ".doc", ".docx")):
        raise HTTPException(400, "Resume must be PDF/DOC/DOCX")
    dest = DATA_DIR / f"resume{Path(file.filename).suffix.lower()}"
    dest.write_bytes(await file.read())
    p = config.profile()
    p["resume_path"] = str(dest)
    db.set_setting("profile", p)
    db.log(f"Resume uploaded: {file.filename}")
    return {"resume_path": str(dest)}


# ---------------- sites / accounts ----------------
@app.get("/api/sites")
def get_sites():
    caps = config.safety()["daily_caps"]
    ats = config.preferences().get("ats_companies", {})
    out = []
    for name, s in SITES.items():
        st = db.site_state(name)
        paused, why = safety.site_paused(name)
        companies = len([c for c in ats.get(name, []) if c.strip()]) if s.kind == "ats" else None
        ready = (bool(companies) if s.kind == "ats" else bool(st["logged_in"])) and not paused and not s.blocked
        out.append({**s.meta(), "logged_in": bool(st["logged_in"]), "ready": ready, "companies": companies,
                    "api_hint": getattr(s, "api_hint", ""),
                    "paused": paused, "pause_reason": why, "last_check": st["last_check"],
                    "consecutive_errors": st["consecutive_errors"],
                    "applied_today": db.applied_today(name), "daily_cap": caps.get(name, 0)})
    return out


@app.get("/api/ats/check")
def ats_check(site: str, company: str):
    s = SITES.get(_site(site))
    if s.kind != "ats":
        raise HTTPException(400, "Not a career-page site")
    ok, err, n = s.check_company(company.strip())
    return {"ok": ok, "error": err, "open_jobs": n}


@app.post("/api/sites/{site}/connect")
def connect(site: str):
    return worker.submit("login", site=_not_blocked(site))


@app.post("/api/sites/{site}/verify")
def verify(site: str):
    return worker.submit("check", site=_not_blocked(site))


def _not_blocked(site: str) -> str:
    name = _site(site)
    if SITES[name].blocked:
        raise HTTPException(400, SITES[name].blocked)
    return name


@app.post("/api/sites/{site}/disconnect")
def disconnect(site: str):
    db.update_site(_site(site), logged_in=0)
    db.log("Marked as disconnected (browser profile kept; delete data/profiles/%s to wipe cookies)" % site, "info", site)
    return {"ok": True}


@app.post("/api/sites/{site}/resume")
def resume(site: str):
    safety.resume_site(_site(site))
    return {"ok": True}


# ---------------- bot ----------------
class RunIn(BaseModel):
    sites: list[str]


@app.post("/api/bot/search")
def run_search(body: RunIn):
    return worker.submit("search", sites=[_site(s) for s in body.sites])


@app.post("/api/bot/apply")
def run_apply(body: RunIn):
    return worker.submit("apply", sites=[_site(s) for s in body.sites])


@app.post("/api/bot/stop")
def stop():
    worker.stop()
    return worker.status()


@app.post("/api/bot/close-browser")
def close_browser():
    return worker.submit("close")


@app.get("/api/bot/status")
def bot_status():
    ok, why = safety.within_active_hours()
    return {**worker.status(), "active_hours_ok": ok, "active_hours_reason": why,
            "mode": config.safety()["mode"], "dry_run": config.safety()["dry_run"],
            "manual_count": db.one(f"SELECT COUNT(*) n FROM jobs WHERE status IN ({','.join('?' * len(MANUAL_STATUSES))})",
                                   MANUAL_STATUSES)["n"]}


# ---------------- jobs ----------------
@app.get("/api/jobs")
def list_jobs(status: str | None = None, site: str | None = None, q: str | None = None, limit: int = 500):
    sql, params = "SELECT * FROM jobs WHERE 1=1", []
    if status == "manual":
        sql += f" AND status IN ({','.join('?' * len(MANUAL_STATUSES))})"; params += MANUAL_STATUSES
    elif status:
        sql += " AND status=?"; params.append(status)
    if site:
        sql += " AND site=?"; params.append(site)
    if q:
        sql += " AND (title LIKE ? OR company LIKE ?)"; params += [f"%{q}%", f"%{q}%"]
    sql += " ORDER BY found_at DESC, score DESC LIMIT ?"
    params.append(min(limit, 2000))
    return db.query(sql, params)


class StatusIn(BaseModel):
    ids: list[int]
    status: str


@app.post("/api/jobs/status")
def set_status(body: StatusIn):
    st = body.status
    if st == "retry":   # hand it back to the bot: the status the apply task picks up in the current mode
        st = "approved" if config.safety()["mode"] == "review" else "new"
    if st not in ("new", "approved", "skipped", "applied_by_you"):
        raise HTTPException(400, "You can only set new / approved / skipped / applied_by_you / retry")
    for i in body.ids:
        db.set_job_status(i, st, "You applied yourself" if st == "applied_by_you" else None)
    return {"updated": len(body.ids)}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: int):
    db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
    return {"ok": True}


# ---------------- stats ----------------
@app.get("/api/stats")
def stats():
    by_status = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
    by_site = db.query("""SELECT site,
        SUM(status IN ('applied','applied_by_you')) applied, SUM(status IN ('new','approved')) pending,
        SUM(status='needs_attention') attention, COUNT(*) total FROM jobs GROUP BY site""")
    start = (datetime.now() - timedelta(days=13)).date()
    rows = db.query("""SELECT substr(applied_at,1,10) d, site, COUNT(*) n FROM jobs
                       WHERE status='applied' AND applied_at>=? GROUP BY d, site""", (start.isoformat(),))
    days = [(start + timedelta(days=i)).isoformat() for i in range(14)]
    daily = [{"date": d, **{g: 0 for g in GROUPS}} for d in days]
    idx = {d: i for i, d in enumerate(days)}
    for r in rows:
        if r["d"] in idx and r["site"] in SITES:
            daily[idx[r["d"]]][SITES[r["site"]].group] += r["n"]
    return {"by_status": {s: by_status.get(s, 0) for s in JOB_STATUSES}, "by_site": by_site, "daily": daily,
            "groups": GROUPS,
            "open_questions": db.one("SELECT COUNT(*) n FROM questions WHERE answer IS NULL OR answer=''")["n"]}


# ---------------- logs ----------------
@app.get("/api/logs")
def logs(limit: int = 200, site: str | None = None):
    if site:
        return db.query("SELECT * FROM logs WHERE site=? ORDER BY id DESC LIMIT ?", (site, limit))
    return db.query("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,))


# ---------------- answer bank ----------------
@app.get("/api/questions")
def questions():
    return db.query("SELECT * FROM questions ORDER BY (answer IS NULL OR answer='') DESC, seen_count DESC")


class QuestionIn(BaseModel):
    question: str
    answer: str


@app.post("/api/questions")
def add_question(body: QuestionIn):
    db.execute("""INSERT INTO questions(question,answer,last_seen) VALUES(?,?,?)
                  ON CONFLICT(question) DO UPDATE SET answer=excluded.answer""",
               (body.question.strip(), body.answer, db.now()))
    return {"ok": True}


class AnswerIn(BaseModel):
    answer: str


@app.put("/api/questions/{qid}")
def answer_question(qid: int, body: AnswerIn):
    db.execute("UPDATE questions SET answer=? WHERE id=?", (body.answer, qid))
    # jobs that failed only because of missing answers can be retried
    return {"ok": True}


@app.delete("/api/questions/{qid}")
def delete_question(qid: int):
    db.execute("DELETE FROM questions WHERE id=?", (qid,))
    return {"ok": True}


# ---------------- frontend (built) ----------------
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = FRONTEND_DIST / path
        return FileResponse(f if path and f.is_file() else FRONTEND_DIST / "index.html")
