from fastapi.testclient import TestClient

from app import db
from app.main import app


def _job(ext, status, error=None):
    db.upsert_job("linkedin", ext, f"https://x/{ext}", f"Dev {ext}", "Co", "Chennai", "", 50)
    jid = db.one("SELECT id FROM jobs WHERE external_id=?", (ext,))["id"]
    db.set_job_status(jid, status, error)
    return jid


def test_apply_yourself_list_and_actions():
    c = TestClient(app)
    a = _job("m1", "needs_attention", "Question not answered: Why us?")
    b = _job("m2", "external", "Applies on company website")
    f = _job("m3", "failed", "Timeout")
    _job("m4", "skipped")
    _job("m5", "applied")
    ids = {j["id"] for j in c.get("/api/jobs?status=manual").json()}
    assert ids == {a, b, f}
    assert c.get("/api/bot/status").json()["manual_count"] == 3

    assert c.post("/api/jobs/status", json={"ids": [a], "status": "applied_by_you"}).status_code == 200
    row = db.one("SELECT status, error FROM jobs WHERE id=?", (a,))
    assert row["status"] == "applied_by_you" and row["error"] == "You applied yourself"
    assert db.applied_today("linkedin") == 1          # your own applications don't use the bot's daily limit

    db.set_setting("safety", {"mode": "review"})
    c.post("/api/jobs/status", json={"ids": [b], "status": "retry"})
    assert db.one("SELECT status FROM jobs WHERE id=?", (b,))["status"] == "approved"
    db.set_setting("safety", {"mode": "auto"})
    c.post("/api/jobs/status", json={"ids": [f], "status": "retry"})
    assert db.one("SELECT status FROM jobs WHERE id=?", (f,))["status"] == "new"
    assert c.get("/api/bot/status").json()["manual_count"] == 0
    assert c.get("/api/stats").json()["by_status"]["applied_by_you"] == 1
    assert c.post("/api/jobs/status", json={"ids": [f], "status": "applied"}).status_code == 400


def test_skill_questions_reuse_bank_whatever_the_wording():
    from app import forms
    bank = {"how many years of work experience do you have with javascript": "3",
            "how many years of react experience do you have": "0"}
    p = {"years_experience": "2.9"}
    assert forms.resolve("How many years of work experience do you have with JavaScript?", p, bank) == "3"  # LinkedIn exact
    assert forms.resolve("How many years of experience do you have in Javascript?", p, bank) == "2.9"
    assert forms.resolve("Years of JavaScript experience?", p, bank) == "2.9"
    assert forms.resolve("How many years of experience do you have in React?", p, bank) == "0"
    assert forms.resolve("How many years of experience do you have in Kotlin?", p, bank) == ""
    assert forms.resolve("Total years of professional experience", p, bank) == "2.9"
    assert forms.match_option(["1 year", "2 years", "3 years", "4+ years"], "2.9") == 2


def test_name_and_phone_fields(page):
    from app import forms
    db.set_setting("profile", {"first_name": "Asha Kiran", "last_name": "Rao", "full_name": "",
                               "phone_country_code": "+91", "phone": "98765 43210"})
    v = lambda i: page.input_value(f"#{i}")
    page.set_content(
        '<form><label for="f">First name</label><input id="f">'
        '<label for="l">Last name</label><input id="l">'
        '<label for="n">Full name</label><input id="n">'
        '<label for="p">Phone</label><input id="p" type="tel">'
        '<label for="m">Mobile number</label><input id="m" type="tel" pattern="[0-9]{10}">'
        '<label for="d">Mobile (digits)</label><input id="d" type="number">'
        '<label for="t">Mobile number without country code</label><input id="t">'
        '<label for="x">Contact number</label><input id="x" maxlength="10"></form>')
    forms.fill_form(page.locator("form"), "x")
    assert (v("f"), v("l"), v("n")) == ("Asha Kiran", "Rao", "Asha Kiran Rao")
    assert v("p") == "+91 9876543210"
    assert v("m") == v("d") == v("t") == v("x") == "9876543210"
    # a form with its own country-code picker (LinkedIn) gets just the number
    page.set_content('<form><label for="cc">Phone country code</label><select id="cc"><option>India (+91)</option></select>'
                     '<label for="p">Mobile phone number</label><input id="p"></form>')
    forms.fill_form(page.locator("form"), "x")
    assert v("p") == "9876543210"
