"""Regression tests for bugs found on the real connected accounts (Dec 2026)."""
from app import db
from app.sites import SITES
from app.sites.base import JobCard
from app.worker import Worker
from conftest import serve

LI_NEW = """<main>
<div role="button" componentkey="job-card-component-ref-111"><div componentkey="job-card-component-ref-111">
  <span>Selected, Angular Developer (Verified job)</span><p>Angular Developer</p><p>Acme</p><p>Greater Chennai Area (On-site)</p>
  <p>Viewed</p><p>·</p><p>Easy Apply</p></div></div>
<div role="button" componentkey="job-card-component-ref-222"><div componentkey="job-card-component-ref-222">
  <p>Frontend Engineer</p><p>Beta Labs</p><p>Chennai, Tamil Nadu, India (Hybrid)</p><p>Easy Apply</p></div></div>
</main>"""

LI_DIALOG = """<main><button aria-label="Easy Apply to this job" onclick="document.getElementById('d').showModal()">Easy Apply</button>
<h2>About the job</h2><div>Angular role. 1-3 years of experience. TypeScript, RxJS.</div></main>
<dialog id="d" data-testid="dialog"><h2>Apply to Acme</h2><p>1/2 pages</p>
  <label for="ph">Mobile phone number</label><input id="ph" type="tel">
  <button onclick="this.parentElement.querySelector('p').textContent='2/2 pages'; this.remove();
     document.getElementById('d').insertAdjacentHTML('beforeend', '<button>Submit application</button>')">Next</button>
  <button aria-label="Dismiss" onclick="document.getElementById('d').close()">Dismiss</button></dialog>"""


def test_linkedin_new_layout_search(page):
    serve(page, {r"linkedin\.com": LI_NEW})
    cards = SITES["linkedin"].search(page, "Angular Developer", "Chennai", 25)
    assert [(c.external_id, c.title, c.company) for c in cards] == [("111", "Angular Developer", "Acme"),
                                                                     ("222", "Frontend Engineer", "Beta Labs")]
    assert "Chennai" in cards[0].location and cards[0].url == "https://www.linkedin.com/jobs/view/111/"


def test_linkedin_new_dialog_dry_run(page):
    db.set_setting("profile", {"phone": "+91 9000000000"})
    serve(page, {r"linkedin\.com": LI_DIALOG})
    status, msg = SITES["linkedin"].apply(page, {"url": "https://www.linkedin.com/jobs/view/111/"}, dry_run=True)
    assert status == "dry_run_ok", msg


def test_results_filtered_to_your_roles_and_cities():
    db.set_setting("preferences", {"keywords": ["Angular Developer", "Full Stack Developer"],
                                   "locations": ["Chennai", "Bengaluru", "Remote"]})
    cards = [JobCard("1", "u1", "Angular Developer", location="Hybrid - Chennai, Pune"),
             JobCard("2", "u2", "C# developer", location="Bengaluru"),
             JobCard("3", "u3", "Senior Angular Developer", location="In office - Pittsburgh"),
             JobCard("4", "u4", "Java Full-Stack Developer", location="Remote only - Everywhere"),
             JobCard("5", "u5", "Angular Developer", location="Remote only - Dubai, United Arab Emirates")]
    Worker()._save_cards("naukri", cards, db.get_setting("preferences"))
    st = {r["external_id"]: r["status"] for r in db.query("SELECT external_id, status FROM jobs")}
    assert st == {"1": "new", "2": "skipped", "3": "skipped", "4": "new", "5": "skipped"}


def test_wellfound_city_redirect_is_not_used(page):
    serve(page, {r"wellfound\.com/role/l/": "<script>location.replace('https://wellfound.com/role/angular-developer')</script>",
                 r"wellfound\.com/role/angular-developer": '<a href="/jobs/1-x">Angular Developer</a>'})
    assert SITES["wellfound"].search(page, "Angular Developer", "Chennai", 25) == []


def test_skill_questions_never_get_total_experience():
    from app.forms import resolve, skill_specific
    p = {"years_experience": "2.9"}
    assert skill_specific("How many years of work experience do you have with .NET Core?")
    assert skill_specific("How many years of Java experience do you have?")
    assert not skill_specific("Please select your total years of professional experience")
    assert not skill_specific("Years of experience in the IT industry")
    assert resolve("How many years of work experience do you have with Angular?", p, {}) == ""
    assert resolve("Total years of professional experience", p, {}) == "2.9"    # as entered
    assert resolve("Please select your total additional months of experience", p, {}) == "0"  # years round up to 3
    bank = {"how many years of work experience do you have with angular": "3"}
    assert resolve("How many years of work experience do you have with Angular?", p, bank) == "3"


def test_option_matching_by_number():
    from app.forms import match_option as m
    assert m(["Select an option", "0", "1", "2", "3"], "2") == 3
    assert m(["Select", "0-1 years", "1-2 years", "2-3 years", "3-5 years"], "2.5") == 3
    assert m(["Select", "1", "2", "3+"], "4") == 3
    assert m(["Select an option", "0", "1", "2", "3", "4"], "2.9") == 4               # whole numbers only -> 3
    assert m(["Select", "0-1 years", "1-2 years", "2-3 years", "3-5 years"], "2.9") == 3
    assert m(["Select an option", "India (+91)"], "India") == 1
    assert m(["Select an option", "Yes", "No"], "maybe") is None


def test_disabled_fields_are_skipped(page):
    from app import forms
    db.set_setting("profile", {"full_name": "A B", "email": "a@b.co"})
    page.set_content('<form><label for="e">Email</label><input id="e" disabled>'
                     '<label for="n">Full name</label><input id="n"></form>')
    forms.fill_form(page.locator("form"), "x")
    assert page.input_value("#n") == "A B" and page.input_value("#e") == ""


LI_DECIMAL = """<main><button aria-label="Easy Apply to this job" onclick="document.getElementById('d').showModal()">Easy Apply</button></main>
<dialog id="d" data-testid="dialog"><h2>Apply to Acme</h2><p id="pg">1/2 pages</p>
  <label for="y">How many years of professional experience do you have?*</label><input id="y" type="text" required>
  <div id="err"></div>
  <button id="next" onclick="if (document.getElementById('y').value.includes('.')) { document.getElementById('err').textContent = 'Invalid input'; }
     else { document.getElementById('pg').textContent = '2/2 pages'; this.remove();
            document.getElementById('d').insertAdjacentHTML('beforeend', '<button>Submit application</button>'); }">Next</button>
  <button aria-label="Dismiss" onclick="document.getElementById('d').close()">Dismiss</button></dialog>"""


def test_linkedin_decimal_rejected_becomes_whole_number(page):
    db.set_setting("profile", {"years_experience": "2.9"})
    serve(page, {r"linkedin\.com": LI_DECIMAL})
    status, msg = SITES["linkedin"].apply(page, {"url": "https://www.linkedin.com/jobs/view/5/"}, dry_run=True)
    assert status == "dry_run_ok", msg
    assert page.input_value("#y") == "3"


def test_number_field_that_refuses_decimals_gets_3(page):
    from app import forms
    db.set_setting("profile", {"years_experience": "2.9"})
    page.set_content('<form><label for="a">Total years of experience</label><input id="a" type="number" step="1">'
                     '<label for="b">Years of relevant experience</label><input id="b" type="text"></form>')
    forms.fill_form(page.locator("form"), "x")
    assert page.input_value("#a") == "3" and page.input_value("#b") == "2.9"

def test_indeed_and_glassdoor_are_blocked(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    for name in ("indeed", "glassdoor"):
        assert SITES[name].blocked
        db.update_site(name, logged_in=1)          # even if an old login is stored
    w = Worker()
    monkeypatch.setattr(w, "_page", lambda s: (_ for _ in ()).throw(AssertionError("browser must not open")))
    assert not w._require_login("indeed") and not w._require_login("glassdoor")
    with TestClient(main.app) as c:
        sites = {s["name"]: s for s in c.get("/api/sites").json()}
        assert sites["indeed"]["blocked"] and not sites["indeed"]["ready"] and not sites["glassdoor"]["ready"]
        assert sites["naukri"]["blocked"] == ""
        assert c.post("/api/sites/indeed/connect").status_code == 400
        assert c.post("/api/sites/glassdoor/verify").status_code == 400
