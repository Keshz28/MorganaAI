"""Live usage metrics for the face's CORE DIAGNOSTICS panel.

Combines three real sources so the user can keep track of consumption:
  - the brain's session totals (tokens / cost-equivalent, from the provider)
  - ElevenLabs character quota (the real monthly voice limit)
  - Deepgram credit balance (transcription budget)

External APIs are polled at most once a minute and never block a reply —
failures just drop that row from the panel.
"""

import os
import time

import requests

_CACHE_SECONDS = 60
_cache: dict = {"at": 0.0, "tts": None, "stt": None}


def _elevenlabs_quota() -> dict | None:
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        return None
    try:
        r = requests.get(
            "https://api.elevenlabs.io/v1/user/subscription",
            headers={"xi-api-key": key},
            timeout=8,
        )
        r.raise_for_status()
        data = r.json()
        return {
            "used": int(data.get("character_count", 0)),
            "limit": int(data.get("character_limit", 0)),
        }
    except (requests.RequestException, ValueError):
        return None


def _deepgram_balance() -> float | None:
    key = os.environ.get("DEEPGRAM_API_KEY")
    if not key:
        return None
    headers = {"Authorization": f"Token {key}"}
    try:
        r = requests.get("https://api.deepgram.com/v1/projects", headers=headers, timeout=8)
        r.raise_for_status()
        projects = r.json().get("projects", [])
        if not projects:
            return None
        pid = projects[0]["project_id"]
        r2 = requests.get(
            f"https://api.deepgram.com/v1/projects/{pid}/balances", headers=headers, timeout=8
        )
        r2.raise_for_status()
        return float(sum(b.get("amount", 0) for b in r2.json().get("balances", [])))
    except (requests.RequestException, ValueError, KeyError):
        return None


def collect(provider, config: dict) -> dict:
    """Everything the diagnostics panel needs, as one JSON-able dict."""
    now = time.time()
    if now - _cache["at"] > _CACHE_SECONDS:
        _cache["tts"] = _elevenlabs_quota()
        _cache["stt"] = _deepgram_balance()
        _cache["at"] = now

    face_cfg = config.get("face", {})
    out = {
        "tokens": provider.usage["tokens"],
        "cost": round(provider.usage["cost"], 4),
        "turns": provider.usage["turns"],
        # Bar scales — config-tunable so the bars stay meaningful to the user.
        "token_scale": int(face_cfg.get("token_bar_scale", 500_000)),
        "cost_scale": float(face_cfg.get("cost_bar_scale_usd", 10.0)),
    }
    if _cache["tts"]:
        out["tts_used"] = _cache["tts"]["used"]
        out["tts_limit"] = _cache["tts"]["limit"]
    if _cache["stt"] is not None:
        out["stt_balance"] = round(_cache["stt"], 2)
    return out
