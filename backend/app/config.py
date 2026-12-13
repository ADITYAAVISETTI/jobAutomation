"""Default settings. Everything here is editable from the dashboard (Settings page)."""
from copy import deepcopy

from . import db

DEFAULT_PROFILE = {
    "first_name": "",           # blank = first word of full_name
    "last_name": "",            # blank = rest of full_name
    "full_name": "",            # blank = first_name + last_name
    "email": "",
    "phone_country_code": "+91",
    "phone": "",                # mobile number, e.g. 98765 43210 (a leading country code is fine too)
    "city": "",
    "country": "India",
    "current_company": "",
    "current_title": "",
    "school": "",               # college / university
    "availability": "",         # e.g. "Immediately" or "30 days notice" (blank = from notice period)
    "heard_about": "Job board",
    "linkedin_url": "",
    "portfolio_url": "",
    "github_url": "",
    "years_experience": "",
    "current_ctc": "",          # e.g. "6 LPA"
    "expected_ctc": "",         # e.g. "10 LPA"
    "notice_period_days": "",   # e.g. "30"
    "willing_to_relocate": "Yes",
    "work_authorization": "Yes",
    "requires_sponsorship": "No",
    "highest_education": "",
    "resume_path": "",          # filled by resume upload
    "cover_note": "Hi, I'm interested in this role and believe my experience is a strong fit. "
                  "I'd love to discuss how I can contribute. Thank you!",
}

DEFAULT_PREFERENCES = {
    "keywords": ["Python Developer"],      # each keyword = one search
    "locations": ["Bengaluru"],
    "remote_only": False,
    "include_terms": [],                   # boost score if found in title/snippet
    "exclude_terms": ["senior director", "unpaid", "internship"],  # skip if in title
    "blocked_companies": [],
    "min_score": 0,
    "max_results_per_search": 25,
    "max_experience_years": 3,         # skip jobs whose minimum required experience is above this
    "skip_unknown_experience": False,  # True = also skip jobs that don't state any experience
    "max_searches_per_run": 6,         # title x city searches per site per run; the next run continues where this stopped
    # Company career pages: the company ids to watch on each system (see Settings for how to find them)
    "ats_companies": {"greenhouse": [], "lever": [], "ashby": [], "workable": []},
}

# Per-site daily caps: (default, hard maximum). Login sites are conservative; no-login career pages
# have no account to protect, so they're higher.
SITE_CAPS = {
    "linkedin": (15, 25), "naukri": (30, 50), "indeed": (20, 30), "wellfound": (15, 25),
    "internshala": (20, 40), "instahyre": (20, 40), "cutshort": (15, 30), "shine": (20, 40),
    "timesjobs": (20, 40), "foundit": (20, 40), "glassdoor": (10, 20), "dice": (10, 20),
    "greenhouse": (20, 50), "lever": (20, 50), "ashby": (20, 50), "workable": (20, 50),
}

# Conservative defaults. Floors below are enforced in safety.py no matter what the user types.
DEFAULT_SAFETY = {
    "mode": "review",            # "review" = you approve each job; "auto" = applies to everything above min_score
    "dry_run": True,             # fill forms but DO NOT submit. Turn off once you've watched it work.
    "daily_caps": {k: v[0] for k, v in SITE_CAPS.items()},
    "hourly_cap": 8,
    "max_per_run": 10,
    "delay_between_apps_sec": [60, 180],
    "delay_between_actions_sec": [1.5, 4.5],
    "typing_delay_ms": [60, 160],
    "long_break_every": 5,       # after N applications take a long break
    "long_break_sec": [300, 600],
    "active_hours": [8, 22],     # only run between 08:00 and 22:00 local time (14 hours)
    "skip_weekends": False,
    "max_consecutive_errors": 3,
    "checkpoint_cooldown_hours": 24,
    "headless": False,           # visible browser - headless is far more likely to be flagged
}

SAFETY_FLOORS = {
    "daily_caps": {k: v[1] for k, v in SITE_CAPS.items()},  # hard maximums
    "hourly_cap_max": 12,
    "min_delay_between_apps": 30,
    "min_delay_between_actions": 0.8,
}


def _merged(key, default):
    stored = db.get_setting(key, {}) or {}
    out = deepcopy(default)
    out.update(stored)
    return out


def profile() -> dict:
    return _merged("profile", DEFAULT_PROFILE)


def preferences() -> dict:
    return _merged("preferences", DEFAULT_PREFERENCES)


def safety() -> dict:
    s = _merged("safety", DEFAULT_SAFETY)
    # enforce hard limits
    caps = {**DEFAULT_SAFETY["daily_caps"], **(s.get("daily_caps") or {})}
    s["daily_caps"] = {k: max(0, min(int(v), SAFETY_FLOORS["daily_caps"].get(k, 20))) for k, v in caps.items()}
    s["hourly_cap"] = max(1, min(int(s["hourly_cap"]), SAFETY_FLOORS["hourly_cap_max"]))
    lo, hi = s["delay_between_apps_sec"]
    lo = max(float(lo), SAFETY_FLOORS["min_delay_between_apps"])
    s["delay_between_apps_sec"] = [lo, max(lo, float(hi))]
    lo, hi = s["delay_between_actions_sec"]
    lo = max(float(lo), SAFETY_FLOORS["min_delay_between_actions"])
    s["delay_between_actions_sec"] = [lo, max(lo, float(hi))]
    return s


def all_settings() -> dict:
    return {"profile": profile(), "preferences": preferences(), "safety": safety(), "floors": SAFETY_FLOORS}
