import time

import pytest
from fastapi.testclient import TestClient

from app import config, db, safety
from app.main import app
from app.sites.base import JobCard, score_job
from conftest import REAL_SLEEP

client = TestClient(app)  # no `with`: don't start the background worker


# ---------------- safety rules ----------------
def test_hard_limits_cannot_be_exceeded():
    db.set_setting("safety", {"daily_caps": {"linkedin": 500, "naukri": -3}, "hourly_cap": 99,
                              "delay_between_apps_sec": [1, 2], "delay_between_actions_sec": [0, 0]})
    s = config.safety()
    assert s["daily_caps"]["linkedin"] == 25
    assert s["daily_caps"]["naukri"] == 0
    assert s["hourly_cap"] == 12
    assert s["delay_between_apps_sec"] == [30, 30]
    assert s["delay_between_actions_sec"][0] >= 0.8


def test_safe_defaults():
    db.set_setting("safety", {})
    s = config.safety()
    assert s["dry_run"] is True and s["mode"] == "review" and s["headless"] is False


def _applied(site, n):
    for i in range(n):
        db.upsert_job(site, f"x{i}", "u", "t", "c", "l", "", 50)
        db.execute("UPDATE jobs SET status='applied', applied_at=? WHERE external_id=?", (db.now(), f"x{i}"))


def test_daily_cap_blocks():
    db.set_setting("safety", {"active_hours": [0, 24], "daily_caps": {"naukri": 2}, "hourly_cap": 12})
    assert safety.can_apply("naukri")[0]
    _applied("naukri", 2)
    ok, why = safety.can_apply("naukri")
    assert not ok and "Daily cap" in why


def test_hourly_cap_blocks_across_sites():
    db.set_setting("safety", {"active_hours": [0, 24], "hourly_cap": 3})
    _applied("naukri", 3)
    ok, why = safety.can_apply("linkedin")
    assert not ok and "Hourly cap" in why


def test_active_hours_block():
    h = time.localtime().tm_hour
    db.set_setting("safety", {"active_hours": [(h + 1) % 24, (h + 1) % 24 or 24]})
    ok, why = safety.can_apply("linkedin")
    assert not ok and "active hours" in why.lower()


def test_checkpoint_pauses_site(page):
    page.set_content("<p>We've detected unusual activity from your account</p>")
    with pytest.raises(safety.CheckpointHit):
        safety.check_page(page, "linkedin")
    paused, why = safety.site_paused("linkedin")
    assert paused and "checkpoint" in why.lower()
    assert not safety.can_apply("linkedin")[0]
    safety.resume_site("linkedin")
    assert not safety.site_paused("linkedin")[0]


def test_normal_page_is_not_a_checkpoint(page):
    page.set_content("<h1>Senior Python Developer</h1><p>Verify your skills in our fun assessment.</p>")
    # 'verify' only matters in the URL, not in normal body text
    safety.check_page(page, "naukri")


def test_captcha_iframe_detected(page):
    page.set_content("<iframe src='https://www.google.com/recaptcha/api2/anchor'></iframe>")
    with pytest.raises(safety.CheckpointHit):
        safety.check_page(page, "indeed")


def test_circuit_breaker():
    db.set_setting("safety", {"max_consecutive_errors": 3})
    safety.record_error("indeed")
    safety.record_error("indeed")
    with pytest.raises(safety.Stopped):
        safety.record_error("indeed")
    assert safety.site_paused("indeed")[0]


def test_stop_interrupts_sleep():
    safety.STOP.set()
    t = time.time()
    with pytest.raises(safety.Stopped):
        REAL_SLEEP(30)
    assert time.time() - t < 1


def test_scoring_excludes_and_blocks():
    db.set_setting("preferences", {"keywords": ["Python Developer"], "exclude_terms": ["intern"],
                                   "blocked_companies": ["BadCorp"], "include_terms": ["django"]})
    assert score_job(JobCard("1", "u", "Python Developer Intern"))[1]
    assert score_job(JobCard("1", "u", "Python Developer", company="BadCorp Ltd"))[1]
    good, _ = score_job(JobCard("1", "u", "Python Developer", snippet="Django"))
    plain, _ = score_job(JobCard("1", "u", "Java Engineer"))
    assert good > plain


# ---------------- API ----------------
def test_api_sites_and_status():
    sites = client.get("/api/sites").json()
    names = {s["name"] for s in sites}
    assert {"linkedin", "naukri", "indeed", "wellfound", "internshala", "instahyre", "cutshort", "shine",
            "timesjobs", "foundit", "glassdoor", "dice", "greenhouse", "lever", "ashby", "workable"} == names
    gh = next(s for s in sites if s["name"] == "greenhouse")
    assert gh["requires_login"] is False and gh["kind"] == "ats" and gh["ready"] is False
    assert client.post("/api/sites/myspace/connect").status_code == 404


def test_api_settings_roundtrip():
    r = client.put("/api/settings", json={"profile": {"full_name": "A B"}, "safety": {"daily_caps": {"indeed": 999}}})
    assert r.json()["profile"]["full_name"] == "A B"
    assert r.json()["safety"]["daily_caps"]["indeed"] == 30


def test_api_job_review_flow():
    db.upsert_job("naukri", "1", "u", "Dev", "C", "L", "", 70)
    jid = client.get("/api/jobs?status=new").json()[0]["id"]
    assert client.post("/api/jobs/status", json={"ids": [jid], "status": "approved"}).status_code == 200
    assert client.get("/api/jobs?status=approved").json()[0]["id"] == jid
    # the UI must never be able to mark something as applied
    assert client.post("/api/jobs/status", json={"ids": [jid], "status": "applied"}).status_code == 400


def test_api_questions_and_stats():
    db.record_question("Do you know Docker?", "linkedin")
    qs = client.get("/api/questions").json()
    assert client.put(f"/api/questions/{qs[0]['id']}", json={"answer": "Yes"}).status_code == 200
    assert db.answer_bank() == {"do you know docker?": "Yes"}
    st = client.get("/api/stats").json()
    assert len(st["daily"]) == 14 and st["open_questions"] == 0


def test_api_resume_upload(tmp_path, monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "DATA_DIR", tmp_path)
    r = client.post("/api/resume", files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert r.status_code == 200 and config.profile()["resume_path"].endswith("resume.pdf")
    assert client.post("/api/resume", files={"file": ("cv.exe", b"x")}).status_code == 400
