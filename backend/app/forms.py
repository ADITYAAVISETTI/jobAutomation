"""Generic application-form filler shared by all sites.

Handles text inputs, textareas, native selects, type-to-search comboboxes, radio groups,
checkbox groups, Yes/No button groups and resume uploads.

It never guesses: if a required field has no answer in your profile or answer bank,
the question is saved to the Answer Bank page and the application is marked
'needs_attention' instead of submitting something wrong.
"""
import math
import re

from . import config, db, safety

PHONE_NATIONAL = r"(10|ten)[- ]?digit|without (the )?(country|\+91)|excluding (the )?country|no country code"

# Matched against the field's label (then against its name/id as a fallback). Order matters.
RULES: list[tuple[str, str]] = [
    (PHONE_NATIONAL, "phone_national"),                 # "mobile number without country code", "10-digit mobile"
    (r"phone.*country|country.*code", "_skip"),          # intl-tel country picker, pre-filled
    (r"first\s*name|given name", "first_name"),
    (r"last\s*name|surname|family name", "last_name"),
    (r"preferred name", "_skip"),
    (r"full\s*name|legal name|^name$|your name", "full_name"),
    (r"e-?mail", "email"),
    (r"phone|mobile|contact number", "phone"),
    (r"linkedin", "linkedin_url"),
    (r"github", "github_url"),
    (r"portfolio|website|personal site", "portfolio_url"),
    (r"notice", "notice_period_days"),
    (r"current.*(ctc|salary|compensation|package)", "current_ctc"),
    (r"expected.*(ctc|salary|compensation|package)|salary expectation|desired salary", "expected_ctc"),
    (r"(additional|extra|remaining) months|months of (professional )?experience|experience.*\bmonths\b", "experience_months"),
    (r"(years|yrs).*(experience)|experience.*(years|yrs)|total experience|how many years", "years_experience"),
    (r"current or previous employer|current (company|employer)|^org$|employer name", "current_company"),
    (r"current or previous job title|current (job )?(title|designation|role)", "current_title"),
    (r"relocat", "willing_to_relocate"),
    (r"sponsor", "requires_sponsorship"),
    (r"authori[sz]ed|legally (allowed|eligible)|right to work|work permit|eligible to work", "work_authorization"),
    (r"when can you start|start date|earliest start|available to (start|join)|joining date", "availability"),
    (r"how (did )?you (hear|heard|find|found|learn)|where did you (hear|find)|referral source|source of application",
     "heard_about"),
    (r"school|university|college|institute", "school"),
    (r"education|degree|qualification", "highest_education"),
    (r"country", "country"),
    (r"city|current location|location|where are you (currently )?(based|located)", "city"),
    (r"cover letter|why .*(interested|join|role|us)|message to|note to|additional information", "cover_note"),
]

LABEL_JS = r"""el => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const ids = v => v.split(/\s+/).map(i => document.getElementById(i)).filter(Boolean).map(e => e.innerText).join(' ');
  if (el.getAttribute('aria-labelledby')) { const t = clean(ids(el.getAttribute('aria-labelledby'))); if (t) return t; }
  if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
  if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l && clean(l.innerText)) return clean(l.innerText); }
  const lab = el.closest('label'); if (lab && clean(lab.innerText)) return clean(lab.innerText);
  let p = el.parentElement;
  for (let i = 0; i < 5 && p; i++, p = p.parentElement) {
    const l = p.querySelector(':scope > label, :scope > legend, :scope > .application-label, :scope > [class*="label" i]');
    if (l && clean(l.innerText)) return clean(l.innerText);
    if (p.querySelectorAll('input:not([type=hidden]),textarea,select').length === 1) {
      const t = clean(p.innerText); if (t && t.length < 200) return t;
    }
  }
  return clean(el.placeholder || '');
}"""

# Question text for a group of options (radios, checkboxes, Yes/No buttons): walk up until the
# container holds text other than the option labels themselves.
GROUP_JS = r"""(el, options) => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const opts = new Set(options.map(o => clean(o).toLowerCase()));
  const isOpt = n => opts.has(clean(n.textContent).toLowerCase());
  let p = el.parentElement;
  for (let i = 0; i < 9 && p; i++, p = p.parentElement) {
    const lb = p.getAttribute && p.getAttribute('aria-labelledby');
    if (lb) { const t = clean(lb.split(/\s+/).map(x => (document.getElementById(x) || {}).innerText || '').join(' ')); if (t && !opts.has(t.toLowerCase())) return t; }
    if (p.tagName === 'FIELDSET') { const lg = p.querySelector('legend'); if (lg) { const t = clean(lg.innerText); if (t && !opts.has(t.toLowerCase())) return t; } }
    // text of the container minus the options themselves (labels wrapping radios/checkboxes, Yes/No buttons...)
    const c = p.cloneNode(true);
    c.querySelectorAll('script, style, input, select, textarea, svg').forEach(n => n.remove());
    c.querySelectorAll('label, button, [role=radio], [role=option], [role=checkbox], span, div, li').forEach(n => { if (c.contains(n) && isOpt(n)) n.remove(); });
    let t = clean(c.textContent);
    // drop option words left dangling at the end ("... in the country? Yes")
    for (let changed = true; changed;) { changed = false;
      for (const o of opts) { if (o && t.toLowerCase().endsWith(' ' + o)) { t = clean(t.slice(0, -o.length)); changed = true; } } }
    if (t.length > 3 && !opts.has(t.toLowerCase())) return t.slice(0, 300);
  }
  return '';
}"""

REQUIRED_JS = r"""el => el.required || el.getAttribute('aria-required') === 'true'"""


def _profile_value(key: str, profile: dict) -> str:
    first, last = (profile.get("first_name") or "").strip(), (profile.get("last_name") or "").strip()
    full = (profile.get("full_name") or "").strip() or f"{first} {last}".strip()
    name = full.split()
    if key == "first_name":
        return first or (name[0] if name else "")
    if key == "last_name":
        return last or (" ".join(name[1:]) if len(name) > 1 else "")
    if key == "full_name":
        return full
    if key in ("phone", "phone_national"):
        code = re.sub(r"[^\d]", "", profile.get("phone_country_code") or "")
        digits = re.sub(r"[^\d]", "", profile.get("phone") or "")
        if code and digits.startswith(code) and len(digits) > 10:
            digits = digits[len(code):]
        if key == "phone_national" or not code:
            return digits
        raw = (profile.get("phone") or "").strip()
        if raw.startswith("+"):
            return raw                                   # already has a country code: as you typed it
        return f"+{code} {digits}" if digits else ""
    if key == "experience_months":
        # a separate "additional months" question comes with a whole-years question, which gets 3 (2.9 rounded up),
        # so the extra months are 0
        return "0"
    # years_experience is used as entered (e.g. 2.9); fields that refuse decimals get whole_up() -> 3
    if key == "availability":
        if profile.get("availability"):
            return profile["availability"]
        n = str(profile.get("notice_period_days") or "").strip()
        return f"{n} days notice" if n.isdigit() else n
    return str(profile.get(key) or "")


GENERAL_EXP = r"(total|overall|work|professional|relevant|industry|full[- ]time|paid|it|software|work-?ex)"


def skill_name(label: str) -> str:
    """The skill a years-of-experience question asks about: 'years of experience with Angular?' -> 'angular',
    'years of Java experience' -> 'java'; '' for general questions ('total years of professional experience')."""
    l = label.lower()
    m = re.search(r"experience\b[^?]*?\b(?:with|in|using|on|working with|working on)\s+(?:the\s+)?([a-z0-9.#+/ -]{2,40})", l)
    if m and not re.match(rf"{GENERAL_EXP}\b|(software|it|tech\w*) (industry|development|field|sector)|this (field|role|industry)|total", m.group(1).strip()):
        return m.group(1).strip(" ?.:-")
    m = re.search(r"years? of ([a-z0-9.#+/-]+(?: [a-z0-9.#+/-]+){0,2}) experience", l)
    if m and not all(re.fullmatch(GENERAL_EXP, w) for w in m.group(1).split()):
        return " ".join(w for w in m.group(1).split() if not re.fullmatch(GENERAL_EXP, w))
    return ""


def skill_specific(label: str) -> bool:
    """'years of experience with Angular' / 'in Python' / 'years of Java experience' -> True;
    'total years of professional experience' / 'experience in the IT industry' -> False."""
    return bool(skill_name(label))


def _skill_from_bank(label: str, bank: dict[str, str], profile: dict) -> str:
    """'years of experience in Javascript?' reuses a saved 'years of work experience with javascript' answer,
    whatever the wording. A decimal answer (2.9) is preferred; fields that refuse it get whole_up() -> 3.
    A saved 3 that is just your 2.9 rounded up (LinkedIn's wording, which refuses decimals) gives 2.9 elsewhere."""
    skill = skill_name(label)
    if not skill or not re.search(r"\byears?\b|\bhow (long|much)\b", label.lower()):
        return ""
    found = [a for q, a in bank.items() if a and re.search(r"\byears?\b|\bhow (long|much)\b", q) and skill_name(q) == skill]
    a = next((a for a in found if "." in a), found[0] if found else "")
    total = str(profile.get("years_experience") or "").strip()
    if a and "." in total and a.strip() == whole_up(total):
        return total
    return a


def normalize(label: str) -> str:
    l = re.sub(r"\s+", " ", (label or "").lower())
    l = l.replace("(optional)", "").replace("✱", "").replace("*", "")
    return l.strip(" ?:.")


def resolve(label: str, profile: dict, bank: dict[str, str], name_hint: str = "") -> str:
    """Answer for a field: answer bank first (exact, then fuzzy), then profile rules."""
    l = normalize(label)
    if l:
        if l in bank:
            return bank[l]
        a = _skill_from_bank(l, bank, profile)   # reworded "years with <skill>" questions
        if a:
            return a
        for q, a in bank.items():
            if (len(q) >= 8 and q in l) or (len(l) >= 15 and l in q):
                return a
    for text in (l, re.sub(r"[\[\]_\-]+", " ", name_hint.lower()).strip()):
        if not text:
            continue
        for pattern, key in RULES:
            if re.search(pattern, text):
                if key in ("years_experience", "experience_months") and skill_specific(text):
                    return ""  # "years with Angular?" is not your total experience: ask once, then the answer bank reuses it
                return "" if key == "_skip" else _profile_value(key, profile)
    return ""


def _is_skip(label: str) -> bool:
    l = normalize(label)
    return not re.search(PHONE_NATIONAL, l) and bool(re.search(r"phone.*country|country.*code|preferred name", l))


def _required(el, label: str) -> bool:
    try:
        if el.evaluate(REQUIRED_JS):
            return True
    except Exception:
        pass
    return "*" in label or "✱" in label


def _label(el) -> str:
    try:
        return el.evaluate(LABEL_JS) or ""
    except Exception:
        return ""


def _hint(el) -> str:
    try:
        return el.get_attribute("name") or el.get_attribute("id") or ""
    except Exception:
        return ""


def _visible(el) -> bool:
    """Visible AND usable: disabled / read-only fields are skipped instead of waiting 30s to type into them."""
    try:
        return el.is_visible() and not el.evaluate("e => e.disabled || e.readOnly || e.getAttribute('aria-disabled') === 'true'")
    except Exception:
        return False


def _type(el, text: str):
    try:
        el.click(timeout=5000)
    except Exception:  # something (an open dropdown) covers it - close it and focus directly
        el.page.keyboard.press("Escape")
        el.focus()
    el.press_sequentially(text, delay=safety.typing_delay())
    safety.pause_action()


def _close_combo(el):
    """Clear what we typed and close the dropdown so it can't cover the next field."""
    try:
        el.press("Control+A")
        el.press("Backspace")
        el.press("Escape")
        el.evaluate("el => el.blur()")
    except Exception:
        pass


def _yes(ans: str) -> bool:
    return ans.strip().lower() in ("yes", "y", "true", "1", "i agree", "agree", "checked")


def whole_up(value: str) -> str:
    """'2.9' -> '3' (for fields and dropdowns that only take whole numbers)."""
    try:
        return str(math.ceil(float(value)))
    except ValueError:
        return value


def match_option(options: list[str], answer: str) -> int | None:
    """Index of the option that fits the answer: exact text, then contained text, then by number
    ("2.75" -> "2", "2 years", "2-3 years", "2+"; never a placeholder like "Select an option")."""
    a = (answer or "").lower().strip()
    if not a:
        return None
    texts = [o.strip().lower() for o in options]
    for i, t in enumerate(texts):
        if t == a:
            return i
    for i, t in enumerate(texts):
        if t and a in t and not re.search(r"select|choose", t):
            return i
    try:
        n = float(a)
    except ValueError:
        return None
    exact = loose = None
    for i, t in enumerate(texts):
        m = re.match(r"^\D{0,12}?(\d+(?:\.\d+)?)\s*(?:(?:-|–|to)\s*(\d+(?:\.\d+)?))?\s*(\+|or more|and above)?", t)
        if not m or re.search(r"select|choose", t):
            continue
        lo = float(m.group(1))
        hi = float(m.group(2)) if m.group(2) else (float("inf") if m.group(3) else None)
        if hi is None:
            if math.ceil(n) == lo:   # whole-number options: 2.9 -> "3"
                return i
            continue
        if exact is None and lo <= n < hi:            # 2.5 -> "2-3 years", not "1-2 years"
            exact = i
        if loose is None and lo <= int(n) <= hi:
            loose = i
    return exact if exact is not None else loose


def _pick_option(page, answer: str) -> bool:
    """Choose from an open listbox: matching option, else 'Other', else the only option."""
    opts = page.locator("[role=option]:visible")
    try:
        opts.first.wait_for(timeout=2500)
    except Exception:
        return False
    texts = [t.strip() for t in opts.all_inner_texts()]
    choice = match_option(texts, answer)
    if choice is None:
        choice = next((i for i, t in enumerate(texts) if t.lower().startswith("other")), None)
    if choice is None and len(texts) == 1 and "no option" not in texts[0].lower() and "no result" not in texts[0].lower():
        choice = 0
    if choice is None:
        return False
    opts.nth(choice).click()
    safety.pause_action()
    return True


def fill_form(container, site: str) -> list[str]:
    """Fill every visible empty field inside `container`. Returns unanswered *required* questions."""
    profile = config.profile()
    bank = db.answer_bank()
    page = container.page
    unanswered: list[str] = []

    def missing(label, required):
        q = normalize(label)[:300] or "(unlabelled field)"
        db.record_question(q, site)
        if required and q not in unanswered:
            unanswered.append(q)

    # ---- resume upload ----
    files = [f for f in container.locator("input[type=file]").all()]
    if files and profile.get("resume_path"):
        resume_like = [f for f in files if re.search(r"resume|cv", f"{_label(f)} {_hint(f)}", re.I)]
        for f in resume_like or files[:1]:
            try:
                if not f.evaluate("el => el.files && el.files.length > 0"):
                    f.set_input_files(profile["resume_path"])
                    safety.pause_action()
            except Exception:
                pass

    # ---- comboboxes (type-to-search dropdowns) ----
    for f in container.locator("input[role=combobox]").all():
        if not _visible(f):
            continue
        try:
            if (f.input_value() or "").strip():
                continue
            # react-select shows the chosen value in a sibling, not in the input
            if f.evaluate("el => { const c = el.closest('[class*=control], [class*=select]'); return !!(c && c.querySelector('[class*=singleValue], [class*=single-value], [class*=multiValue]')); }"):
                continue
        except Exception:
            continue
        label, hint = _label(f), _hint(f)
        if _is_skip(label):
            continue
        ans = resolve(label, profile, bank, hint)
        if ans:
            _type(f, ans)
            if _pick_option(page, ans):
                continue
            _close_combo(f)
        missing(label, _required(f, label))

    # ---- text inputs & textareas ----
    sel = ("input:not([type=hidden]):not([type=file]):not([type=radio]):not([type=checkbox])"
           ":not([type=submit]):not([type=button]):not([role=combobox]):not([type=search]), textarea")
    for f in container.locator(sel).all():
        try:
            if not _visible(f) or not f.is_editable() or (f.input_value() or "").strip():
                continue
        except Exception:
            continue
        label, hint = _label(f), _hint(f)
        if "g-recaptcha" in hint or _is_skip(label):
            continue
        ans = resolve(label, profile, bank, hint)
        phone = bool(ans) and ans == _profile_value("phone", profile) and ans.startswith("+")
        if phone and (f.get_attribute("type") == "number" or (f.get_attribute("inputmode") or "") == "numeric"
                      or 0 < int(f.get_attribute("maxlength") or 0) < len(ans)
                      or re.search(r"country code|\(\+\d{1,3}\)", re.sub(PHONE_NATIONAL, "", (container.inner_text() or "").lower()))):
            # digits-only box, too short for +91, or the form has its own country-code picker (LinkedIn)
            ans = _profile_value("phone_national", profile)
        if f.get_attribute("type") == "number" or re.search(r"numeric|decimal", f.get_attribute("inputmode") or ""):
            m = re.search(r"\d+(\.\d+)?", ans)
            ans = m.group(0) if m else ""
        if ans:
            _type(f, ans)
            # field rejects decimals (number input with step=1, "whole number" pattern...) -> rounded-up whole number
            if re.fullmatch(r"\d+\.\d+", ans):
                try:
                    if not f.evaluate("e => e.checkValidity()"):
                        f.fill("")
                        _type(f, whole_up(ans))
                except Exception:
                    pass
            # phone box rejects "+91 98..." (pattern / country code picked separately) -> just the 10 digits
            if phone and ans.startswith("+"):
                try:
                    if not f.evaluate("e => e.checkValidity()"):
                        f.fill("")
                        _type(f, _profile_value("phone_national", profile))
                except Exception:
                    pass
            try:  # autocomplete suggestions (city etc.)
                opt = page.locator("[role=listbox] [role=option]").first
                if opt.is_visible(timeout=600):
                    opt.click()
            except Exception:
                pass
        elif _required(f, label):
            missing(label, True)

    # ---- native selects ----
    for f in container.locator("select").all():
        if not _visible(f):
            continue
        try:
            current = f.evaluate("el => el.options[el.selectedIndex] ? el.options[el.selectedIndex].text : ''")
            if current and not re.search(r"select|choose|^-+$|please", current, re.I):
                continue
        except Exception:
            continue
        label = _label(f)
        ans = resolve(label, profile, bank, _hint(f))
        chosen = False
        if ans:
            options = f.evaluate("el => [...el.options].map(o => o.text)")
            i = match_option(options, ans)
            if i is not None:
                f.select_option(index=i)
                chosen = True
                safety.pause_action()
        if not chosen:
            missing(label, _required(f, label))

    # ---- radio & checkbox groups (grouped by name) ----
    for kind in ("radio", "checkbox"):
        groups: dict[str, list] = {}
        for el in container.locator(f"input[type={kind}]").all():
            if _visible(el):
                groups.setdefault(_hint(el) or f"_anon{len(groups)}", []).append(el)
        for name, els in groups.items():
            if any(e.is_checked() for e in els):
                continue
            option_labels = [_label(e) for e in els]
            single = kind == "checkbox" and len(els) == 1
            question = option_labels[0] if single else (els[0].evaluate(GROUP_JS, option_labels) or "")
            required = any(_required(e, "") for e in els) or "*" in question or "✱" in question
            ans = resolve(question, profile, bank, "" if single else name)
            if single:
                if ans and _yes(ans):
                    _check(els[0])
                elif not ans:
                    missing(question, required)
                continue
            wanted = [a.strip().lower() for a in re.split(r"[,;|]", ans) if a.strip()] if ans else []
            hit = False
            for e, lab in zip(els, option_labels):
                l, v = lab.lower().strip(), (e.get_attribute("value") or "").lower()
                if any(w == l or w == v or (len(w) > 2 and l.startswith(w)) for w in wanted):
                    _check(e)
                    hit = True
                    if kind == "radio":
                        break
            if not hit:
                missing(question, required)

    # ---- Yes/No button groups (e.g. Ashby) ----
    seen_parents = set()
    for b in container.locator("button:visible").all():
        try:
            txt = (b.inner_text() or "").strip().lower()
        except Exception:
            continue
        if txt not in ("yes", "no"):
            continue
        parent = b.evaluate_handle("el => el.parentElement")
        key = parent.evaluate("el => el.dataset.jaFill || (el.dataset.jaFill = Math.random().toString(36).slice(2))")
        if key in seen_parents:
            continue
        seen_parents.add(key)
        pressed = parent.evaluate("el => [...el.querySelectorAll('button')].some(x => x.getAttribute('aria-pressed') === 'true' || /active|selected/i.test(x.className))")
        if pressed:
            continue
        question = b.evaluate(GROUP_JS, ["Yes", "No"])
        ans = resolve(question, profile, bank)
        if ans and ans.strip().lower() in ("yes", "no"):
            container.locator(f"[data-ja-fill='{key}'] button", has_text=re.compile(f"^{ans.strip()}$", re.I)).first.click()
            safety.pause_action()
        else:
            # can't tell if these are required; record but let the form's own validation decide
            missing(question, "*" in question)

    return unanswered


def _check(el):
    try:
        el.check(force=True, timeout=3000)
    except Exception:
        try:
            el.evaluate("el => el.labels && el.labels[0] && el.labels[0].click()")
        except Exception:
            pass
    safety.pause_action()


SUCCESS_RE = re.compile(r"thank(s| you) for (applying|your (application|interest))|application (has been |was )?"
                        r"(submitted|received|sent)|we('ve| have) received your application|successfully applied", re.I)


def submission_outcome(page) -> tuple[bool, str]:
    """After clicking submit: (success, error text)."""
    try:
        body = page.locator("body").inner_text(timeout=5000)
    except Exception:
        body = ""
    if SUCCESS_RE.search(body):
        return True, ""
    errs = page.locator("[role=alert]:visible, .error:visible, [class*=error-message]:visible, [aria-invalid=true]")
    msg = ""
    try:
        if errs.count():
            msg = re.sub(r"\s+", " ", " | ".join(errs.all_inner_texts()))[:200]
    except Exception:
        pass
    return False, msg
