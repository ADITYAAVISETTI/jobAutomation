"""Mock HTML that mirrors each site's markup (as targeted by the adapters)."""

# ---------------- LinkedIn ----------------
LINKEDIN_SEARCH = """<ul>
""" + "".join(f"""<li data-occludable-job-id="{i}"><div class="job-card-container">
<a class="job-card-list__title--link"><strong>Python Developer {i}</strong></a>
<div class="artdeco-entity-lockup__subtitle">Acme {i}</div>
<div class="artdeco-entity-lockup__caption">Bengaluru, India</div></div></li>""" for i in range(1, 6)) + "</ul>"


def linkedin_job(extra_question=False, easy=True):
    q3 = ('<label for=q>Describe your favourite design pattern</label><input id=q required>' if extra_question else '')
    return f"""<h1>Python Developer</h1>
<button class="jobs-apply-button">{'Easy Apply' if easy else 'Apply'}</button>
<div id=modal class="jobs-easy-apply-modal" role="dialog" style="display:none"></div>
<div id=sent></div>
<script>
const m = document.getElementById('modal');
const steps = [
 `<label for=cc>Phone country code</label><select id=cc><option>India (+91)</option></select>
  <label for=ph>Mobile phone number</label><input id=ph required>
  <button aria-label="Continue to next step" onclick="go(1)">Next</button>`,
 `<label for=y>How many years of professional experience do you have?</label><input id=y type=text inputmode=numeric required>
  {q3}
  <fieldset><legend>Are you willing to relocate?</legend>
   <input type=radio name=r id=r1 value=Yes><label for=r1>Yes</label>
   <input type=radio name=r id=r2 value=No><label for=r2>No</label></fieldset>
  <button aria-label="Review your application" onclick="go(2)">Review</button>`,
 `<input type=checkbox id=follow-company-checkbox checked><label for=follow-company-checkbox>Follow</label>
  <button aria-label="Submit application" onclick="submitApp()">Submit</button>`,
];
function go(i) {{
  const req = [...m.querySelectorAll('input[required]')].filter(x => !x.value);
  if (req.length) {{ m.insertAdjacentHTML('beforeend','<div class="artdeco-inline-feedback--error">Please enter a valid answer</div>'); return; }}
  window.answers = Object.assign(window.answers||{{}}, Object.fromEntries([...m.querySelectorAll('input')].map(x=>[x.id, x.type==='radio'||x.type==='checkbox'?x.checked:x.value])));
  m.innerHTML = '<button aria-label="Dismiss" onclick="dismiss()">x</button>' + steps[i];
}}
function dismiss() {{ m.insertAdjacentHTML('beforeend','<button onclick="m.style.display=\\'none\\';window.discarded=true">Discard</button>'); }}
function submitApp() {{ window.followed = document.getElementById('follow-company-checkbox').checked; window.submitted = true;
  m.innerHTML = '<button aria-label="Dismiss" onclick="m.style.display=\\'none\\'">x</button><p>Your application was sent to Acme</p>'; }}
document.querySelector('.jobs-apply-button').onclick = () => {{ m.style.display='block'; m.innerHTML = '<button aria-label="Dismiss" onclick="dismiss()">x</button>' + steps[0]; }};
</script>"""


# ---------------- Naukri ----------------
NAUKRI_SEARCH = "".join(f"""<div class="srp-jobtuple-wrapper" data-job-id="10{i}">
<a class="title" href="https://www.naukri.com/job-listings-python-dev-acme-10{i}?src=x">Python Developer {i}</a>
<a class="comp-name">Acme {i}</a><span class="locWdth">Bengaluru</span><span class="job-desc">Django, REST APIs</span></div>""" for i in range(1, 5))


def naukri_job(company_site=False, chatbot_q="What is your notice period?", chips=("15 Days", "30 Days", "60 Days")):
    if company_site:
        return '<button id="company-site-button">Apply on company site</button>'
    chip_html = "".join(f"<label onclick='done(\"{c}\")'>{c}</label>" for c in chips)
    return f"""<button id="apply-button">Apply</button>
<div class="chatbot_DrawerContentWrapper" style="display:none">
  <div class="botMsg">{chatbot_q}</div><div class="ssrc__radio-btn-container">{chip_html}</div></div>
<div id=res></div>
<script>
document.getElementById('apply-button').onclick = () => document.querySelector('.chatbot_DrawerContentWrapper').style.display='block';
function done(c) {{ window.answer = c; document.querySelector('.chatbot_DrawerContentWrapper').style.display='none';
  document.getElementById('res').innerText = 'You have successfully applied'; }}
</script>"""


# ---------------- Indeed ----------------
INDEED_SEARCH = "".join(f"""<div class="job_seen_beacon"><h2><a class="jcs-JobTitle" data-jk="jk{i}">Backend Engineer {i}</a></h2>
<span data-testid="company-name">Globex {i}</span><div data-testid="text-location">Remote</div></div>""" for i in range(1, 4))

INDEED_JOB = """<main id=app><button id="indeedApplyButton">Apply now</button></main>
<script>
const app = document.getElementById('app');
const steps = [
 `<label for=n>Full name</label><input id=n required><label for=e>Email</label><input id=e type=email required>
  <button onclick="next(1)">Continue</button>`,
 `<label for=c>Expected salary (CTC)</label><input id=c required><button onclick="next(2)">Review your application</button>`,
 `<button onclick="window.submitted=true; app.innerHTML='<h1>Your application has been submitted!</h1>'">Submit your application</button>`];
function next(i){ window.vals = Object.assign(window.vals||{}, Object.fromEntries([...app.querySelectorAll('input')].map(x=>[x.id,x.value]))); app.innerHTML = steps[i]; }
document.getElementById('indeedApplyButton').onclick = () => app.innerHTML = steps[0];
</script>"""

# ---------------- Wellfound ----------------
WELLFOUND_SEARCH = "".join(f"""<div><h2>Startup {i}</h2><a href="/jobs/55{i}-python-engineer">Python Engineer {i}</a></div>""" for i in range(1, 4))

WELLFOUND_JOB = """<button id=ap>Apply</button><div id=dlg></div>
<script>
document.getElementById('ap').onclick = () => document.getElementById('dlg').innerHTML =
 `<div role="dialog"><textarea></textarea><button onclick="window.note=document.querySelector('textarea').value;window.submitted=true">Send application</button></div>`;
</script>"""

CHECKPOINT = "<h1>Let's do a quick security check</h1>"
