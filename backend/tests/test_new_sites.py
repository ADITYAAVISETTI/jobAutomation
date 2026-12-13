"""Form filler upgrades, career-page (ATS) sites and the shared job-board engine."""
import pytest

from app import db, forms, safety
from app.sites import SITES
from app.sites.base import ApplyResult, location_matches, title_matches
from app.worker import Worker
from conftest import serve

PROFILE = {"full_name": "Asha Rao", "email": "asha@example.com", "phone": "+91 98765 43210", "city": "Bengaluru",
           "country": "India", "years_experience": "3", "notice_period_days": "30", "expected_ctc": "12 LPA",
           "current_company": "Acme", "current_title": "Backend Developer", "linkedin_url": "https://linkedin.com/in/asha",
           "github_url": "https://github.com/asha", "willing_to_relocate": "Yes", "work_authorization": "Yes",
           "requires_sponsorship": "No", "highest_education": "Bachelor's Degree", "school": "IIT Madras",
           "cover_note": "Hi team!"}


def answer(qa):
    db.execute("INSERT INTO questions(question, answer) VALUES (?, ?) ON CONFLICT(question) DO UPDATE SET answer=excluded.answer", qa)


@pytest.fixture(autouse=True)
def profile():
    db.set_setting("profile", PROFILE)


# ---------------- form filler ----------------
COMBO_PAGE = """<form>
<label for=country>Country*</label>
<input id=country role=combobox aria-required=true oninput="show(this)">
<div id=lb role=listbox></div>
<label for=deg>Degree*</label><input id=deg role=combobox aria-required=true oninput="show(this)">
<script>
const OPTS = {country: ['Indonesia','India','Ireland'], deg: ["High School", "Bachelor's Degree", "Master's Degree"]};
function show(el){ const lb = document.getElementById('lb'); const v = el.value.toLowerCase();
  lb.innerHTML = OPTS[el.id].filter(o => o.toLowerCase().includes(v)).map(o => `<div role=option onclick="pick('${el.id}', this.innerText)">${o}</div>`).join(''); }
function pick(id, v){ document.getElementById(id).value = v; document.getElementById('lb').innerHTML=''; window['picked_'+id] = v; }
</script></form>"""


def test_combobox(page):
    page.set_content(COMBO_PAGE)
    assert forms.fill_form(page.locator("form"), "greenhouse") == []
    assert page.evaluate("window.picked_country") == "India"
    assert page.evaluate("window.picked_deg") == "Bachelor's Degree"


LEVER_LIKE = """<form>
<ul><li class="application-question"><label><div class="application-label">Full name<span>✱</span></div>
  <div class="application-field"><input name=name required></div></label></li>
<li><label><div class="application-label">Current company</div><div><input name=org></div></label></li>
<li><label><div class="application-label">LinkedIn URL</div><div><input name="urls[LinkedIn]"></div></label></li>
<li><label><div class="application-label">Current location<span>✱</span></div><div><input name=location required></div></label></li></ul>
<div class="custom-question"><div class="text">What languages do you speak?✱</div>
 <ul><li><label><input type=checkbox name="cards[x][field0]" value=English required>English</label></li>
     <li><label><input type=checkbox name="cards[x][field0]" value=Hindi required>Hindi</label></li>
     <li><label><input type=checkbox name="cards[x][field0]" value=Tamil required>Tamil</label></li></ul></div>
<div><label><input type=checkbox name=consent required> I consent to the privacy policy</label></div>
</form>"""


def test_lever_style_labels_and_checkbox_groups(page):
    page.set_content(LEVER_LIKE)
    unanswered = forms.fill_form(page.locator("form"), "lever")
    assert page.input_value("input[name=name]") == "Asha Rao"
    assert page.input_value("input[name=org]") == "Acme"
    assert page.input_value("input[name='urls[LinkedIn]']") == "https://linkedin.com/in/asha"
    assert page.input_value("input[name=location]") == "Bengaluru"
    # unknown required groups are reported, never guessed
    assert any("languages" in q for q in unanswered)
    assert any("consent" in q for q in unanswered)
    assert not page.is_checked("input[value=English]")
    # once answered in the bank they are filled
    answer(("what languages do you speak", "English, Hindi"))
    answer(("i consent to the privacy policy", "Yes"))
    assert forms.fill_form(page.locator("form"), "lever") == []
    assert page.is_checked("input[value=English]") and page.is_checked("input[value=Hindi]") and not page.is_checked("input[value=Tamil]")
    assert page.is_checked("input[name=consent]")


WORKABLE_LIKE = """<form>
<div><span>Are you willing to relocate?</span>
 <fieldset role=radiogroup><label><input type=radio name=r1 value=true required>YES</label><label><input type=radio name=r1 value=false required>NO</label></fieldset></div>
<div><span>Do you require visa sponsorship?</span>
 <fieldset role=radiogroup><label><input type=radio name=r2 value=true required>YES</label><label><input type=radio name=r2 value=false required>NO</label></fieldset></div>
</form>"""


def test_radio_question_outside_fieldset(page):
    page.set_content(WORKABLE_LIKE)
    assert forms.fill_form(page.locator("form"), "workable") == []
    assert page.evaluate("document.querySelector('input[name=r1]:checked').parentElement.innerText") == "YES"
    assert page.evaluate("document.querySelector('input[name=r2]:checked').parentElement.innerText") == "NO"


ASHBY_LIKE = """<form>
<div class="q"><label>Are you authorized to work in the country where the job is located?</label>
 <div><input type=checkbox style="display:none"><button type=button onclick="this.setAttribute('aria-pressed','true');window.auth='Yes'">Yes</button><button type=button onclick="window.auth='No'">No</button></div></div>
<div class="q"><label>Will you require sponsorship?</label>
 <div><button type=button onclick="window.sp='Yes'">Yes</button><button type=button onclick="window.sp='No'">No</button></div></div>
</form>"""


def test_yes_no_buttons(page):
    page.set_content(ASHBY_LIKE)
    forms.fill_form(page.locator("form"), "ashby")
    assert page.evaluate("window.auth") == "Yes" and page.evaluate("window.sp") == "No"


def test_invisible_captcha_is_not_a_checkpoint(page):
    page.set_content("""<h1>Apply</h1>
      <iframe src="https://www.recaptcha.net/recaptcha/enterprise/anchor?k=x&size=invisible" width=256 height=60></iframe>
      <div style="position:absolute;top:-10000px"><iframe src="https://www.recaptcha.net/recaptcha/enterprise/bframe?k=x" width=400 height=580></iframe></div>
      <div style="visibility:hidden"><iframe src="https://newassets.hcaptcha.com/captcha/v1/x/static/hcaptcha.html" width=400 height=600></iframe></div>""")
    safety.check_page(page, "greenhouse")  # must not raise
    page.set_content('<iframe src="https://newassets.hcaptcha.com/captcha/v1/x/static/hcaptcha.html#frame=challenge" width=400 height=600></iframe>')
    with pytest.raises(safety.CheckpointHit):
        safety.check_page(page, "lever", pause=False)
    assert not safety.site_paused("lever")[0]  # career pages are never paused


# ---------------- matching ----------------
def test_title_and_location_matching():
    assert title_matches("Senior Software Engineer, Python", ["Python Developer"])
    assert not title_matches("Account Executive", ["Python Developer"])
    assert title_matches("Software Engineer II", ["Software Engineer"])
    assert location_matches("Bangalore, India", ["Bengaluru"])
    assert not location_matches("San Francisco", ["Bengaluru"])
    # whole words only
    assert not title_matches("Design Recruiter", ["UI Developer"])
    assert not title_matches("Inside Sales", ["SDE"])
    assert title_matches("SDE II - Frontend", ["SDE"])
    assert title_matches("Front End Engineer", ["Frontend Developer"])
    assert title_matches("Full-Stack Engineer (Angular)", ["Full Stack Developer"])
    # remote must be open to India
    assert location_matches("Remote", ["Remote"])
    assert location_matches("Remote - India", ["Remote"])
    assert location_matches("Anywhere", ["Remote"], is_remote=True)
    assert not location_matches("Remote - US", ["Remote"])
    assert not location_matches("SF, NYC, remote", ["Bengaluru", "Remote"])
    assert not location_matches("Remote - Colombia", ["Remote"], is_remote=True)


# ---------------- ATS ----------------
ATS_FORM = """<form id=application>
<label for=fn>First Name*</label><input id=fn required>
<label for=ln>Last Name*</label><input id=ln required>
<label for=em>Email*</label><input id=em type=email required>
<label for=ph>Phone*</label><input id=ph type=tel required>
<label for=res>Resume/CV</label><input id=res type=file>
<label for=q1>Who is your current or previous employer?*</label><input id=q1 required>
{extra}
<button type=submit onclick="event.preventDefault(); window.vals = Object.fromEntries([...document.querySelectorAll('input')].map(i=>[i.id,i.value])); document.body.innerHTML='<h1>Thank you for applying!</h1>'">Submit application</button>
</form>"""


def test_ats_search_all_filters(monkeypatch):
    gh = SITES["greenhouse"]
    db.set_setting("preferences", {"keywords": ["Python Developer"], "locations": ["Bengaluru", "Remote"],
                                   "ats_companies": {"greenhouse": ["acme"]}})
    monkeypatch.setattr(type(gh), "list_jobs", lambda self, c: [
        {"id": 1, "title": "Backend Engineer (Python)", "location": "Bangalore, India", "remote": False, "url": "u1"},
        {"id": 2, "title": "Python Engineer", "location": "Berlin", "remote": False, "url": "u2"},
        {"id": 3, "title": "Senior Python Developer", "location": "Anywhere", "remote": True, "url": "u3"},
        {"id": 4, "title": "Sales Manager", "location": "Bangalore", "remote": False, "url": "u4"}])
    from app import config
    cards = gh.search_all(config.preferences())
    assert [c.external_id for c in cards] == ["acme:1", "acme:3"]


def test_ats_apply_submit_and_dry_run(page, tmp_path):
    resume = tmp_path / "cv.pdf"
    resume.write_bytes(b"%PDF-1.4")
    db.set_setting("profile", {**PROFILE, "resume_path": str(resume)})
    serve(page, {r"greenhouse": ATS_FORM.format(extra="")})
    job = {"url": "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=1"}
    res, _ = SITES["greenhouse"].apply(page, job, dry_run=True)
    assert res == ApplyResult.DRY_RUN and page.evaluate("window.vals") is None
    assert page.evaluate("document.getElementById('res').files.length") == 1
    res, msg = SITES["greenhouse"].apply(page, job, dry_run=False)
    assert (res, msg) == (ApplyResult.APPLIED, "Submitted")
    assert page.evaluate("window.vals")["q1"] == "Acme" and page.evaluate("window.vals")["fn"] == "Asha"


def test_ats_unknown_question_and_captcha(page):
    extra = '<label for=q2>Why do you want to work here?*</label><textarea id=q2 required></textarea>'
    serve(page, {r"lever": ATS_FORM.format(extra=extra)})
    res, msg = SITES["lever"].apply(page, {"url": "https://jobs.lever.co/acme/1/apply"}, dry_run=False)
    assert res == ApplyResult.NEEDS_ATTENTION and "why do you want" in msg.lower()

    captcha = ATS_FORM.format(extra="").replace("document.body.innerHTML='<h1>Thank you for applying!</h1>'",
        "document.body.insertAdjacentHTML('beforeend', '<iframe src=\\'https://hcaptcha.com/captcha/x#challenge\\' width=400 height=500></iframe>')")
    serve(page, {r"ashby": captcha})
    res, msg = SITES["ashby"].apply(page, {"url": "https://jobs.ashbyhq.com/acme/1/application"}, dry_run=False)
    assert res == ApplyResult.NEEDS_ATTENTION and "CAPTCHA" in msg
    assert not safety.site_paused("ashby")[0]


def test_worker_ats_needs_no_login(page, monkeypatch):
    db.set_setting("safety", {"active_hours": [0, 24], "dry_run": False})
    serve(page, {r"greenhouse": ATS_FORM.format(extra="")})
    db.upsert_job("greenhouse", "acme:1", "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=1", "Dev", "Acme", "", "", 80)
    db.execute("UPDATE jobs SET status='approved'")
    w = Worker()
    monkeypatch.setattr(w, "_page", lambda s: page)
    w._task_apply(["greenhouse"])  # site_state.logged_in is 0 - must not matter
    assert db.query("SELECT status FROM jobs")[0]["status"] == "applied"


# ---------------- job boards (shared engine) ----------------
BOARD_SEARCH = {
    "internshala": ("internshala.com/jobs/", """<div class="individual_internship" internshipid="111"><a class="job-title-href" href="/job/detail/python-dev-111">Python Developer</a><p class="company-name"> Honhr </p><p class="locations">Bangalore</p></div>""", ("111", "Python Developer", "Honhr")),
    "instahyre": ("instahyre.com/", """<div class="employer-block"><a id=employer-profile-opportunity href="https://www.instahyre.com/job-447614-python-developer-at-topdoc-bangalore/"><h2 class="company-name">TopDoc - Python Developer</h2></a></div>""", ("447614", "Python Developer", "TopDoc")),
    "cutshort": ("cutshort.io/jobs/", """<div><div><h2><a href="https://cutshort.io/job/GenAI-Engineer-Bengaluru-Recruiting-Bond-df0ghzq0">GenAI Engineer</a></h2><a href="/company/recruiting-bond">Recruiting Bond</a></div></div>""", ("df0ghzq0", "GenAI Engineer", "Recruiting Bond")),
    "shine": ("shine.com/job-search", """<article itemtype="https://schema.org/ListItem"><span class="result-card_company__V6mN_">JOBS HUB HR</span><h2><a href="/jobs/python-developer/jobs-hub-hr/20216787?jobtype=rs">Python Developer</a></h2></article>""", ("20216787", "Python Developer", "JOBS HUB HR")),
    "timesjobs": ("timesjobs.com/job-search", """<div class="srp-card"><h2>Analyst Automation</h2><div><span>Empower</span></div><a href="https://www.timesjobs.com/job-detail/analyst-automation-jobid-kYTk3F0&source=srp"></a></div>""", ("kYTk3F0", "Analyst Automation", "Empower")),
    "foundit": ("foundit.in/srp", """<div class="srpResultCardContainer"><div id="70258879" class="cardContainer"><div class="jobTitle"> AWS Python Developer </div><div class="companyName"><p> AQUASoft </p></div><div class="details location">Bengaluru</div></div></div>""", ("70258879", "AWS Python Developer", "AQUASoft")),
    "glassdoor": ("glassdoor.co.in/Job", """<ul><li data-test="jobListing" data-jobid="1010273802288"><a data-test="job-title" href="https://www.glassdoor.co.in/job-listing/full-stack-JV_KO0.htm?jl=1010273802288">Senior Python Developer</a><span class="EmployerProfile_compactEmployerName__bz6Fb">CrowdStrike</span><div data-test="emp-location">Bengaluru</div></li></ul>""", ("1010273802288", "Senior Python Developer", "CrowdStrike")),
    "dice": ("dice.com/jobs", """<div data-testid="job-card" data-job-guid="5a63e35e-f6ee"><a data-testid="job-search-job-card-link" aria-label="View Details for Senior Python Developer (2b9612f0cbfd)" href="/job-detail/5a63e35e-f6ee"></a><a aria-label="Company Logo" href="/company-profile/1">logo</a><a href="/company-profile/1">BCforward</a></div>""", ("5a63e35e-f6ee", "Senior Python Developer", "BCforward")),
}


@pytest.mark.parametrize("site", list(BOARD_SEARCH))
def test_board_search(page, site):
    pattern, html, expect = BOARD_SEARCH[site]
    serve(page, {pattern.replace(".", r"\."): html})
    cards = SITES[site].search(page, "Python Developer", "Bengaluru", 10)
    assert cards, f"{site}: nothing parsed"
    c = cards[0]
    assert (c.external_id, c.title, c.company) == expect
    assert c.url.startswith("https://")


BOARD_JOB_MODAL = """<h1>Python Developer</h1><button id=ap onclick="document.getElementById('m').style.display='block'">Apply now</button>
<div id=m role=dialog style="display:none">
 <label for=cov>Why should you be hired for this role?*</label><textarea id=cov required></textarea>
 <label for=ph>Mobile number*</label><input id=ph required>
 <button onclick="window.sent={cov:cov.value, ph:ph.value}; document.body.innerHTML='<p>Application submitted successfully</p>'">Submit</button>
</div>"""


def test_board_apply_modal(page):
    answer(("why should you be hired for this role", "I build reliable APIs."))
    serve(page, {r"internshala\.com/job/detail": BOARD_JOB_MODAL})
    job = {"url": "https://internshala.com/job/detail/python-dev-111"}
    res, _ = SITES["internshala"].apply(page, job, dry_run=True)
    assert res == ApplyResult.DRY_RUN and page.evaluate("window.sent") is None
    res, msg = SITES["internshala"].apply(page, job, dry_run=False)
    assert res == ApplyResult.APPLIED, msg
    assert page.evaluate("window.sent") == {"cov": "I build reliable APIs.", "ph": "+91 98765 43210"}


def test_board_one_click_and_external(page):
    serve(page, {r"shine\.com/jobs": """<button onclick="window.clicked=1;document.body.insertAdjacentHTML('beforeend','<p>You have successfully applied</p>')">Apply</button>"""})
    job = {"url": "https://www.shine.com/jobs/python-developer/x/20216787"}
    res, _ = SITES["shine"].apply(page, job, dry_run=True)
    assert res == ApplyResult.DRY_RUN and page.evaluate("window.clicked") is None
    res, _ = SITES["shine"].apply(page, job, dry_run=False)
    assert res == ApplyResult.APPLIED and page.evaluate("window.clicked") == 1

    serve(page, {r"glassdoor": "<a href='https://company.example/apply'>Apply on employer site</a>"})
    res, _ = SITES["glassdoor"].apply(page, {"url": "https://www.glassdoor.co.in/job-listing/x"}, dry_run=False)
    assert res == ApplyResult.EXTERNAL


def test_board_checkpoint_pauses_login_site(page):
    serve(page, {r"foundit": "<h1>Access Denied</h1><p>Too many requests</p>"})
    with pytest.raises(safety.CheckpointHit):
        SITES["foundit"].apply(page, {"url": "https://www.foundit.in/job/1"}, dry_run=False)
    assert safety.site_paused("foundit")[0]


def test_board_login_detection(page):
    serve(page, {r"cutshort": "<a href='/login'>Login</a>"})
    page.goto("https://cutshort.io/")
    assert SITES["cutshort"].is_logged_in(page) is False
    serve(page, {r"cutshort": "<a href='/profile'>My profile</a>"})
    page.goto("https://cutshort.io/")
    assert SITES["cutshort"].is_logged_in(page) is True
