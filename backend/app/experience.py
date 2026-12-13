"""Read the experience a job asks for ("2-5 years", "3+ yrs", "minimum 4 years of experience"...).

Used twice: on search results (cheap, skips obvious mismatches early) and on the job page right
before applying. When a posting lists several numbers ("3+ years overall, 5+ years of Java") we take
the highest minimum, so a job is only kept if *every* stated requirement fits your limit.
"""
import re

from . import config

N = r"(\d{1,2}(?:\.\d)?)"
Y = r"(?:years?|yrs?)"
PATTERNS = [
    # 2-5 years, 2 – 5 yrs, 2 to 5 Years
    ("range", re.compile(rf"(?<![\d.]){N}\s*(?:-|–|—|to)\s*{N}\s*\+?\s*{Y}", re.I)),
    # 3+ years
    ("plus", re.compile(rf"(?<![\d.]){N}\s*\+\s*{Y}", re.I)),
    # minimum / at least / more than 4 years
    ("min", re.compile(rf"(?:minimum|min\.?|at\s*least|atleast|more than|over)\s*(?:of\s*)?{N}\s*\+?\s*{Y}", re.I)),
    # 4 years of (relevant / hands-on ...) experience
    ("plain", re.compile(rf"(?<![\d.\-–]){N}\s*{Y}\s*(?:of\s*)?(?:[a-z/&,.-]+\s+){{0,4}}?(?:experience|exp)\b", re.I)),
    # Experience: 4 years / Exp 4 yrs
    ("label", re.compile(rf"\b(?:experience|exp)\.?\s*(?:required|needed)?\s*[:\-]?\s*{N}\s*\+?\s*{Y}", re.I)),
]
FRESHER = re.compile(r"\bfreshers?\b|\b0\s*(?:-|to)\s*1\s*" + Y, re.I)


def parse(text: str) -> dict | None:
    """{'min': float, 'max': float|None, 'text': '2-5 yrs'} or None if the text states no requirement."""
    if not text:
        return None
    found = []
    for kind, rx in PATTERNS:
        for m in rx.finditer(text):
            lo = float(m.group(1))
            hi = float(m.group(2)) if kind == "range" else None
            if lo > 30 or (hi is not None and (hi > 40 or hi < lo)):
                continue
            found.append((lo, hi))
    if not found:
        return {"min": 0.0, "max": 1.0, "text": "fresher"} if FRESHER.search(text) else None
    lo = max(f[0] for f in found)
    his = [f[1] for f in found if f[0] == lo and f[1] is not None]
    hi = max(his) if his else None
    fmt = lambda v: f"{v:g}"  # noqa: E731
    return {"min": lo, "max": hi, "text": f"{fmt(lo)}-{fmt(hi)} yrs" if hi is not None else f"{fmt(lo)}+ yrs"}


def limit() -> float:
    return float(config.preferences().get("max_experience_years", 3))


def too_senior(req: dict | None) -> str | None:
    """Reason to skip, or None if the requirement fits (or isn't stated)."""
    if req and req["min"] > limit():
        return f"needs {req['text']} (your limit: {limit():g} yrs)"
    return None


def gate_text(text: str) -> tuple[str | None, dict | None]:
    req = parse(text)
    return too_senior(req), req
