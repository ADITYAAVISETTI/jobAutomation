"""Single background worker that owns the browser.

Playwright's sync API is bound to the thread that started it, and running only one
browser action at a time is itself a safety measure, so everything browser-related
goes through this queue.
"""
import queue
import random
import threading
import traceback

from playwright.sync_api import sync_playwright

from . import config, db, experience, safety
from .db import DATA_DIR
from .sites import SITES
from .sites.base import ApplyResult, location_matches, score_job, title_matches

PROFILES = DATA_DIR / "profiles"
PROFILES.mkdir(exist_ok=True)


class Worker:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.current: str | None = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="browser-worker")
        self._pw = None
        self._ctx = None
        self._ctx_site = None

    # ---------- public ----------
    def start(self):
        self.thread.start()

    def submit(self, kind: str, **kw):
        safety.STOP.clear()
        self.q.put((kind, kw))
        return self.status()

    def stop(self):
        safety.STOP.set()
        with self.q.mutex:
            self.q.queue.clear()
        db.log("Stop requested - halting after current action", "warning")

    def status(self):
        return {"running": self.current is not None, "current": self.current,
                "queued": self.q.qsize(), "browser_open_for": self._ctx_site,
                "stop_requested": safety.STOP.is_set()}

    # ---------- browser ----------
    def _page(self, site: str):
        if self._ctx_site != site:
            self._close()
            if self._pw is None:
                self._pw = sync_playwright().start()
            opts = dict(user_data_dir=str(PROFILES / site), headless=bool(config.safety()["headless"]),
                        viewport={"width": 1366, "height": 820}, locale="en-IN", timezone_id="Asia/Kolkata")
            try:
                # your installed Google Chrome (separate bot profile per site; your own Chrome profile is never touched)
                self._ctx = self._pw.chromium.launch_persistent_context(channel="chrome", **opts)
            except Exception as e:
                db.log(f"Google Chrome couldn't start ({str(e)[:120]}); using the built-in browser instead", "warn", site)
                self._ctx = self._pw.chromium.launch_persistent_context(**opts)
            self._ctx_site = site
        try:
            pages = self._ctx.pages
            page = pages[0] if pages else self._ctx.new_page()
            page.title()  # raises if the window was closed by the user
            return page
        except Exception:
            self._close()
            return self._page(site)

    def _close(self):
        try:
            if self._ctx:
                self._ctx.close()
        except Exception:
            pass
        self._ctx, self._ctx_site = None, None

    # ---------- loop ----------
    def _run(self):
        while True:
            kind, kw = self.q.get()
            self.current = f"{kind} {kw.get('site') or ','.join(kw.get('sites') or [])}".strip()
            try:
                getattr(self, f"_task_{kind}")(**kw)
            except safety.Stopped as e:
                db.log(f"Stopped: {e}", "warning")
            except safety.CheckpointHit as e:
                db.log(f"{e}. All automation for this site is paused.", "error")
            except Exception as e:
                db.log(f"Task {kind} crashed: {e}", "error")
                traceback.print_exc()
            finally:
                self.current = None

    def _task_login(self, site):
        s = SITES[site]
        page = self._page(site)
        page.goto(s.login_url, wait_until="domcontentloaded")
        db.log("Browser opened. Log in manually (complete OTP/CAPTCHA yourself), "
               "then click 'Verify login' in the dashboard.", "info", site)

    def _logged_in(self, site, open_home=False) -> bool:
        """Login check that survives the Chrome window being closed mid-check (retries once in a fresh window)."""
        s = SITES[site]
        for attempt in range(2):
            page = self._page(site)
            try:
                if open_home and not page.url.startswith("http"):
                    page.goto(s.home_url, wait_until="domcontentloaded")
                    safety.sleep(3)
            except Exception:
                pass
            ok = s.is_logged_in(page)
            if ok or not self._window_gone(page):
                return ok
            db.log("Chrome window was closed - reopening it", "info", site)
            self._close()
        return False

    def _window_gone(self, page) -> bool:
        try:
            return page.is_closed() or not self._ctx or not self._ctx.pages
        except Exception:
            return True

    def _task_check(self, site):
        ok = self._logged_in(site, open_home=True)
        db.update_site(site, logged_in=int(ok), last_check=db.now())
        db.log("Login verified ✓" if ok else "Not logged in yet", "info" if ok else "warning", site)

    def _task_close(self):
        self._close()

    def _require_login(self, site) -> bool:
        if SITES[site].blocked:   # Indeed / Glassdoor: never searched or applied to
            db.log(f"Skipped: {SITES[site].blocked}", "info", site)
            return False
        if not SITES[site].requires_login:
            return True
        st = db.site_state(site)
        if not st["logged_in"]:
            db.log("Skipped: not connected. Use Accounts > Connect first.", "warning", site)
            return False
        if not self._logged_in(site):
            db.update_site(site, logged_in=0)
            db.log("Session expired - please reconnect", "warning", site)
            return False
        return True

    def _task_search(self, sites):
        prefs = config.preferences()
        for site in sites:
            paused, why = safety.site_paused(site)
            if paused:
                db.log(f"Skipped search: {why}", "warning", site)
                continue
            if not self._require_login(site):
                continue
            s = SITES[site]
            if hasattr(s, "search_all"):  # career pages: public job-board APIs, no browser needed
                if not s.companies():
                    db.log("No companies configured (Settings > Company career pages)", "warning", site)
                    continue
                try:
                    cards = s.search_all(prefs)
                    safety.record_success(site)
                except safety.Stopped:
                    raise
                except Exception as e:
                    db.log(f"Search failed: {e}", "error", site)
                    continue
                self._save_cards(site, cards, prefs)
                continue
            page = self._page(site)
            for kw, loc in self._next_combos(site, prefs):
                db.log(f"Searching '{kw}' in '{loc or 'anywhere'}'", "info", site)
                try:
                    cards = s.search(page, kw, loc, int(prefs["max_results_per_search"]))
                    safety.record_success(site)
                except (safety.Stopped, safety.CheckpointHit):
                    raise
                except Exception as e:
                    db.log(f"Search failed: {e}", "error", site)
                    safety.record_error(site)
                    continue
                self._save_cards(site, cards, prefs)
                safety.sleep(random.uniform(20, 45))

    def _save_cards(self, site, cards, prefs):
        new = too_senior = 0
        for c in cards:
            score, skip = score_job(c)
            # sites pad results with loosely related jobs ("C# developer" for "Angular Developer"): keep your roles and cities only
            if not skip and prefs.get("keywords") and not title_matches(c.title, prefs["keywords"]):
                skip = "title doesn't match your job titles"
            if not skip and c.location and prefs.get("locations") and \
                    not location_matches(c.location, prefs["locations"], "remote" in c.location.lower()):
                skip = f"location '{c.location[:60]}' isn't one of your cities"
            why, req = experience.gate_text(f"{c.title}\n{c.snippet}")
            if not skip and why:
                skip, too_senior = f"Experience: {why}", too_senior + 1
            elif not skip and req is None and prefs.get("skip_unknown_experience"):
                skip = "Experience: not stated"
            if db.upsert_job(site, c.external_id, c.url, c.title, c.company, c.location, c.snippet[:500], score,
                             req["text"] if req else None):
                new += 1
                if skip or score < int(prefs.get("min_score", 0)):
                    row = db.one("SELECT id FROM jobs WHERE site=? AND external_id=?", (site, c.external_id))
                    db.set_job_status(row["id"], "skipped", skip or "below min score")
        db.log(f"Found {len(cards)} jobs, {new} new" + (f", {too_senior} skipped for experience" if too_senior else ""),
               "info", site)

    def _next_combos(self, site, prefs) -> list[tuple[str, str]]:
        """Many titles x many cities is too much for one run, so each run takes the next few and remembers where it stopped."""
        combos = [(k, l) for k in prefs["keywords"] for l in (prefs["locations"] or [""])]
        if not combos:
            return []
        n = max(1, min(int(prefs.get("max_searches_per_run", 6)), 10, len(combos)))
        cursors = db.get_setting("search_cursor", {}) or {}
        start = int(cursors.get(site, 0)) % len(combos)
        picked = [combos[(start + i) % len(combos)] for i in range(n)]
        cursors[site] = (start + n) % len(combos)
        db.set_setting("search_cursor", cursors)
        if len(combos) > n:
            db.log(f"Searching {n} of {len(combos)} title/city combinations this run; the next run continues from here",
                   "info", site)
        return picked

    def _task_apply(self, sites):
        s_cfg = config.safety()
        dry = bool(s_cfg["dry_run"])
        status_filter = "approved" if s_cfg["mode"] == "review" else "new"
        min_score = int(config.preferences().get("min_score", 0))
        done = 0
        for site in sites:
            ok, why = safety.can_apply(site)
            if not ok:
                db.log(f"Not applying: {why}", "warning", site)
                if "active hours" in why.lower() or "weekend" in why.lower():
                    return
                continue
            if not self._require_login(site):
                continue
            jobs = db.query(f"SELECT * FROM jobs WHERE site=? AND status=? AND score>=? ORDER BY score DESC LIMIT ?",
                            (site, status_filter, min_score, int(s_cfg["max_per_run"])))
            if not jobs:
                db.log(f"No '{status_filter}' jobs to apply to", "info", site)
                continue
            s, page = SITES[site], self._page(site)
            for job in jobs:
                ok, why = safety.can_apply(site)
                if not ok:
                    db.log(f"Stopping: {why}", "warning", site)
                    break
                if done >= int(s_cfg["max_per_run"]):
                    db.log("max_per_run reached", "info")
                    return
                # re-check stored experience against the *current* limit (you may have changed it since the search)
                why = experience.too_senior(experience.parse(job.get("experience") or ""))
                if why:
                    db.set_job_status(job["id"], "skipped", f"Experience: {why}")
                    db.log(f"Skipped {job['title']}: {why}", "info", site)
                    continue
                db.set_job_status(job["id"], "applying")
                db.log(f"{'[DRY RUN] ' if dry else ''}Applying: {job['title']} @ {job['company']}", "info", site)
                try:
                    result, msg = s.apply(page, job, dry)
                    db.set_job_status(job["id"], result, msg)
                    db.log(f"{result}: {msg}", "success" if result in (ApplyResult.APPLIED, ApplyResult.DRY_RUN) else "info", site)
                    safety.record_success(site)
                except (safety.Stopped, safety.CheckpointHit) as e:
                    db.set_job_status(job["id"], status_filter, f"interrupted: {e}")
                    raise
                except Exception as e:
                    db.set_job_status(job["id"], "failed", str(e)[:300])
                    db.log(f"Apply error: {e}", "error", site)
                    safety.record_error(site)
                    result = ApplyResult.FAILED
                if result in (ApplyResult.APPLIED, ApplyResult.DRY_RUN):
                    done += 1
                    safety.between_applications(done)
                else:
                    safety.sleep(random.uniform(10, 25))


worker = Worker()
