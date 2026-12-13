# Job Auto-Apply

A local app that finds jobs, lets you review them in a dashboard, and applies for you at a careful, human-like pace.

## Supported sites (16)

| Type | Sites | Login |
|---|---|---|
| Job boards: India | Naukri, Indeed, Internshala, Instahyre, Cutshort, Shine, TimesJobs, Foundit (Monster) | You log in once (Accounts → Connect) |
| Job boards: Global | LinkedIn, Wellfound, Glassdoor, Dice | You log in once |
| Company career pages | Greenhouse, Lever, Ashby, Workable (thousands of companies use these) | **None.** Add company ids in Settings |

Search on every job board was checked against its live public page. Apply flows marked **beta** use a shared engine
that hasn't been watched on a logged-in account yet, so run them in dry-run mode first. Career-page apply was checked
on real Greenhouse, Lever, Ashby and Workable forms (dry run, with a fake profile).
Not included: Hirist/IIMJobs (no listings visible without login) and sites that only redirect to company pages.

> ⚠️ Automating these sites breaks their Terms of Service (LinkedIn and Indeed especially). The safety features lower the risk of a restriction but can't remove it. Use it at your own risk and keep the limits low.

## Run it

Double-click `run.bat`, or:

```bash
# backend (from backend/)
..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
# dashboard dev server with hot reload (optional, from frontend/)
npm run dev        # http://localhost:5173
```

Open http://127.0.0.1:8000.

## First-time setup

1. **Settings**: fill in your profile, upload your resume, and set job titles and locations.
2. **Accounts → Connect**: a Chrome window opens. Log in yourself (OTP and CAPTCHA included), then click **Verify login**.
3. **Dashboard → Find jobs**: the bot searches the connected sites.
4. **Review queue**: approve the jobs you want.
5. **Dashboard → Apply to approved**: watch the browser. **Dry run is ON by default**, so forms are filled but never submitted.
6. Check **Answer bank** for questions the bot couldn't answer. Answer them, then re-approve the "Needs attention" jobs.
7. Once the dry runs look right, turn **Dry run** off in Settings.

## Safety features

| Feature | Where |
|---|---|
| Manual login, no stored passwords; persistent per-site browser profiles | `worker.py` |
| Daily cap per site + hourly cap, with hard maximums the settings can't exceed | `config.py` `SAFETY_FLOORS` |
| Random delays between clicks, keystrokes and applications; long breaks | `safety.py` |
| Active-hours window, optional weekend skip | `safety.py` |
| CAPTCHA/checkpoint detection → site paused 24h (never bypassed) | `safety.check_page` |
| Circuit breaker after N consecutive errors | `safety.record_error` |
| Single worker: one browser, one site, one action at a time | `worker.py` |
| Review mode (approve each job) + dry run, both on by default | Settings |
| Never guesses unknown required questions | `forms.py` |
| Visible (non-headless) browser by default | Settings |

## Layout

```
backend/app/
  main.py        FastAPI routes + serves the built dashboard
  worker.py      background browser worker (Playwright)
  safety.py      rate limits, delays, checkpoint detection, kill switch
  forms.py       generic form filler + answer bank
  config.py      default settings and hard safety limits
  db.py          SQLite (data/jobs.db)
  sites/         one adapter per site: search() and apply()
frontend/src/    React dashboard (Vite)
data/            database, resume, browser profiles (private, git-ignored)
```

## Maintenance

Job sites change their HTML often. When a site starts failing (see the Activity log, or a site pauses after repeated errors), update the CSS selectors in `backend/app/sites/<site>.py`. Run in dry-run mode first after any change.
