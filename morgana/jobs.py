"""Job radar — remote/freelance IT jobs from free, open job boards.

The walled-garden sites (LinkedIn, JobStreet) block programmatic access, but
the same company postings appear on open boards that expose free JSON APIs.
We pull from three, normalise them to one shape, filter for IT + freelance/
remote, and remember what we've seen so only genuinely new jobs are surfaced.

Sources (all free, no API key):
  - RemoteOK    https://remoteok.com/api
  - Remotive    https://remotive.com/api/remote-jobs
  - Arbeitnow   https://www.arbeitnow.com/api/job-board-api

Stored human-readable in data/jobs.json — the newest matches, capped. A job's
stable `id` doubles as the seen-marker for dedup and the handle the tools use.
"""

import html
import json
import re
import time
from pathlib import Path

import requests

from .config import PROJECT_ROOT

_UA = {"User-Agent": "MorganaAI/1.0 (personal job assistant)"}
_TIMEOUT = 15
_MAX_STORED = 120  # keep the most recent N matched jobs


def _store_path(config: dict) -> Path:
    return PROJECT_ROOT / config["paths"]["data_dir"] / "jobs.json"


def _clean(text: str, limit: int = 280) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")  # strip HTML tags
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:limit] + ("…" if len(text) > limit else "")


# ---- source adapters: each returns a list of normalised job dicts ----


def _fetch_remoteok() -> list[dict]:
    r = requests.get("https://remoteok.com/api", headers=_UA, timeout=_TIMEOUT)
    r.raise_for_status()
    out = []
    for j in r.json():
        if not isinstance(j, dict) or "id" not in j or "position" not in j:
            continue  # first element is a legal/notice blob
        out.append(
            {
                "id": f"remoteok:{j['id']}",
                "source": "RemoteOK",
                "title": j.get("position", ""),
                "company": j.get("company", ""),
                "url": j.get("url") or j.get("apply_url", ""),
                "tags": [t.lower() for t in j.get("tags", [])],
                "location": j.get("location") or "Remote",
                "date": (j.get("date") or "")[:10],
                "snippet": _clean(j.get("description", "")),
            }
        )
    return out


def _fetch_remotive() -> list[dict]:
    r = requests.get(
        "https://remotive.com/api/remote-jobs",
        params={"limit": 100},
        headers=_UA,
        timeout=_TIMEOUT,
    )
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        out.append(
            {
                "id": f"remotive:{j.get('id')}",
                "source": "Remotive",
                "title": j.get("title", ""),
                "company": j.get("company_name", ""),
                "url": j.get("url", ""),
                "tags": [t.lower() for t in j.get("tags", [])]
                + [str(j.get("category", "")).lower()],
                "location": j.get("candidate_required_location") or "Remote",
                "date": (j.get("publication_date") or "")[:10],
                "snippet": _clean(j.get("description", "")),
            }
        )
    return out


def _fetch_arbeitnow() -> list[dict]:
    r = requests.get(
        "https://www.arbeitnow.com/api/job-board-api", headers=_UA, timeout=_TIMEOUT
    )
    r.raise_for_status()
    out = []
    for j in r.json().get("data", []):
        out.append(
            {
                "id": f"arbeitnow:{j.get('slug')}",
                "source": "Arbeitnow",
                "title": j.get("title", ""),
                "company": j.get("company_name", ""),
                "url": j.get("url", ""),
                "tags": [str(t).lower() for t in (j.get("tags", []) + j.get("job_types", []))],
                "location": j.get("location") or "Remote",
                "date": "",
                "snippet": _clean(j.get("description", "")),
                "remote": bool(j.get("remote")),
            }
        )
    return out


_SOURCES = {
    "remoteok": _fetch_remoteok,
    "remotive": _fetch_remotive,
    "arbeitnow": _fetch_arbeitnow,
}


def fetch_all(config: dict) -> list[dict]:
    """Pull every enabled source; a broken source is skipped, not fatal."""
    enabled = config["jobs"].get("sources", list(_SOURCES))
    jobs: list[dict] = []
    for name in enabled:
        fn = _SOURCES.get(name)
        if not fn:
            continue
        try:
            jobs.extend(fn())
        except (requests.RequestException, ValueError, KeyError):
            continue  # one board down shouldn't blind the radar
    return jobs


def _matched_keyword(haystack: str, keywords: list[str]) -> str | None:
    """Whole-word/phrase match, so 'ios' doesn't hit 'studios' nor 'react'
    hit 'reaction'. Returns the keyword that matched, for diagnostics."""
    for kw in keywords:
        if re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", haystack):
            return kw
    return None


def _norm(text: str) -> str:
    """Lowercase and turn every non-alphanumeric run into a single space, so
    'Full-Stack', 'Front/Back end', 'Node.js' all tokenise cleanly."""
    return " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip() + " "


def matches(job: dict, config: dict) -> bool:
    """True if the job looks like IT and fits the wanted job types.

    Match on the TITLE only. Tags are unreliable — job boards let companies
    tag postings with their whole tech stack, so a 'Social Media Manager' at a
    dev shop carries 'golang'/'php' tags. A job's title is the honest signal
    of what it actually is."""
    jc = config["jobs"]
    haystack = _norm(job["title"])
    it_kw = [k.lower() for k in jc["it_keywords"]]
    hit = _matched_keyword(haystack, it_kw)
    if hit is None:
        return False
    job["matched_on"] = hit  # remembered for the store, handy for tuning
    # Job-type gate. "any" = accept all IT jobs regardless of arrangement.
    types = [t.lower() for t in jc.get("job_types", ["any"])]
    if "any" in types:
        return True
    type_text = haystack + _norm(job.get("location", "")) + _norm(job["snippet"])
    return any(t in type_text for t in types)


def load_stored(config: dict) -> list[dict]:
    path = _store_path(config)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _save_stored(config: dict, jobs: list[dict]) -> None:
    path = _store_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(jobs[:_MAX_STORED], indent=2, ensure_ascii=False), encoding="utf-8"
    )


def find_new(config: dict) -> list[dict]:
    """Fetch, filter to IT matches, and return only jobs not seen before.
    Newly found matches are prepended to the store."""
    stored = load_stored(config)
    seen = {j["id"] for j in stored}
    fresh = [j for j in fetch_all(config) if j["id"] not in seen and matches(j, config)]
    for j in fresh:
        j["found_at"] = time.strftime("%Y-%m-%d %H:%M")
    if fresh:
        _save_stored(config, fresh + stored)
    return fresh
