"""Account-protection layer. Every browser action goes through here.

Precautions implemented:
  * per-site daily caps + global hourly cap (with hard maximums the UI can't exceed)
  * randomized human-like delays between actions, typing, and applications
  * periodic long breaks
  * active-hours window / optional weekend skip
  * checkpoint / CAPTCHA / "unusual activity" detection -> immediate stop + site cooldown
    (we never try to solve or bypass a CAPTCHA)
  * circuit breaker: N consecutive errors pauses the site
  * global kill switch (Stop button)
  * one browser, one site, one action at a time (single worker thread)
"""
import random
import re
import threading
import time
from datetime import datetime, timedelta

from . import config, db

STOP = threading.Event()


class Stopped(Exception):
    """Raised when the user hits Stop or a safety rule halts automation."""


class CheckpointHit(Exception):
    """Site showed a CAPTCHA / security checkpoint."""


CHECKPOINT_URL_PATTERNS = re.compile(
    r"checkpoint|challenge|captcha|/authwall|verify|security-check|unusual|blocked|cf_chl", re.I)
CHECKPOINT_TEXT_PATTERNS = re.compile(
    r"unusual activity|verify you are (a )?human|are you a robot|security check|"
    r"let's do a quick security check|complete the captcha|temporarily restricted|"
    r"too many requests|access denied|we've restricted your account", re.I)


def sleep(seconds: float):
    """Interruptible sleep."""
    end = time.time() + seconds
    while time.time() < end:
        if STOP.is_set():
            raise Stopped("Stopped by user")
        time.sleep(min(0.5, end - time.time()))


def pause_action():
    lo, hi = config.safety()["delay_between_actions_sec"]
    sleep(random.uniform(lo, hi))


def typing_delay() -> float:
    lo, hi = config.safety()["typing_delay_ms"]
    return random.uniform(lo, hi)


def within_active_hours() -> tuple[bool, str]:
    s = config.safety()
    now = datetime.now()
    if s.get("skip_weekends") and now.weekday() >= 5:
        return False, "Weekend (skip_weekends is on)"
    start, end = s["active_hours"]
    if not (int(start) <= now.hour < int(end)):
        return False, f"Outside active hours {start}:00-{end}:00"
    return True, ""


def site_paused(site: str) -> tuple[bool, str]:
    st = db.site_state(site)
    if st and st["paused_until"] and datetime.fromisoformat(st["paused_until"]) > datetime.now():
        return True, f"Paused until {st['paused_until']}: {st['pause_reason']}"
    return False, ""


def can_apply(site: str) -> tuple[bool, str]:
    if STOP.is_set():
        return False, "Stop requested"
    ok, why = within_active_hours()
    if not ok:
        return False, why
    paused, why = site_paused(site)
    if paused:
        return False, why
    s = config.safety()
    cap = s["daily_caps"].get(site, 10)
    if db.applied_today(site) >= cap:
        return False, f"Daily cap reached for {site} ({cap})"
    if sum(db.applied_last_hour(x) for x in s["daily_caps"]) >= s["hourly_cap"]:
        return False, f"Hourly cap reached ({s['hourly_cap']})"
    return True, ""


def pause_site(site: str, hours: float, reason: str):
    until = (datetime.now() + timedelta(hours=hours)).isoformat(timespec="seconds")
    db.update_site(site, paused_until=until, pause_reason=reason)
    db.log(f"Site paused for {hours}h: {reason}", "error", site)


def resume_site(site: str):
    db.update_site(site, paused_until=None, pause_reason=None, consecutive_errors=0)
    db.log("Site resumed manually", "info", site)


def record_success(site: str):
    db.update_site(site, consecutive_errors=0)


def record_error(site: str):
    st = db.site_state(site)
    n = (st["consecutive_errors"] or 0) + 1
    db.update_site(site, consecutive_errors=n)
    if n >= config.safety()["max_consecutive_errors"]:
        pause_site(site, 2, f"{n} consecutive errors - check selectors / site layout")
        raise Stopped(f"{site}: too many consecutive errors")


CHALLENGE_JS = r"""() => {
  // Many forms load an *invisible* reCAPTCHA/hCaptcha that never shows anything (a badge or an
  // off-screen frame). Only count a challenge a human would actually see and have to solve.
  const frames = [...document.querySelectorAll('iframe')].filter(f => /captcha|challenges\.cloudflare|arkoselabs|funcaptcha/i.test(f.src || ''));
  for (const f of frames) {
    if (/size=invisible/i.test(f.src)) continue;
    const r = f.getBoundingClientRect(), s = getComputedStyle(f);
    if (s.visibility === 'hidden' || s.display === 'none' || +s.opacity === 0) continue;
    if (r.width < 60 || r.height < 60) continue;                    // badge / 0x0 frames
    if (r.bottom < 0 || r.right < 0 || r.top > innerHeight * 3) continue;  // parked off-screen
    let p = f.parentElement, hidden = false;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) { const ps = getComputedStyle(p); if (ps.visibility === 'hidden' || +ps.opacity === 0 || ps.display === 'none') { hidden = true; break; } }
    if (!hidden) return true;
  }
  return !!document.querySelector('#captcha-internal, #challenge-form, #cf-challenge-running');
}"""


def visible_challenge(page) -> bool:
    try:
        return bool(page.evaluate(CHALLENGE_JS))
    except Exception:
        return False


def check_page(page, site: str, pause: bool = True):
    """Call after every navigation. Halts everything if the site is challenging us.
    pause=False (no-login career pages): raise without pausing the site - the job is just
    handed back to you to finish manually."""
    url = page.url or ""
    hit = bool(CHECKPOINT_URL_PATTERNS.search(url))
    if not hit:
        try:
            hit = visible_challenge(page)
            if not hit:
                body = page.locator("body").inner_text(timeout=3000)[:5000]
                hit = bool(CHECKPOINT_TEXT_PATTERNS.search(body))
        except Exception:
            pass
    if hit and not pause:
        raise CheckpointHit(f"{site}: CAPTCHA shown")
    if hit:
        hours = config.safety()["checkpoint_cooldown_hours"]
        pause_site(site, hours, f"Security checkpoint/CAPTCHA detected at {url[:120]}. "
                               "Solve it manually in the browser, then wait before resuming.")
        raise CheckpointHit(f"{site}: checkpoint detected")


def between_applications(count_this_run: int):
    s = config.safety()
    if s["long_break_every"] and count_this_run and count_this_run % int(s["long_break_every"]) == 0:
        lo, hi = s["long_break_sec"]
        secs = random.uniform(lo, hi)
        db.log(f"Taking a long break ({int(secs)}s)")
        sleep(secs)
    else:
        lo, hi = s["delay_between_apps_sec"]
        secs = random.uniform(lo, hi)
        db.log(f"Waiting {int(secs)}s before next application")
        sleep(secs)
