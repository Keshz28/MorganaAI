# MorganaAI

A voice-first, JARVIS-like personal assistant. See [AGENT.md](AGENT.md) for the full spec.

## Setup

Requires Python 3.11+ and [Claude Code](https://claude.com/claude-code) installed and signed in (the brain runs on your Claude subscription — no API credits needed).

```powershell
cd C:\Users\suras\Documents\MorganaAI
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# .env holds keys for Tier 3 voice (Deepgram, ElevenLabs) — not needed yet
```

## Run (Tier 1 — text)

```powershell
python -m morgana
```

Type to talk. `/quit` to exit.

## Build status

| Tier | Layer | Status |
|------|-------|--------|
| 1 | Brain — text conversation loop | ✅ |
| 2 | Hands — tool registry | ✅ |
| 3 | Ears & mouth — push-to-talk voice | ✅ built — needs your mic test (keys in `.env`) |
| 4 | Memory — durable facts | ✅ |
| 5 | Heartbeat — proactive checks | ✅ |
| 6 | Rails — confirmation gate, audit, kill switch | ✅ |

## Daily use

```powershell
python -m morgana          # text
python -m morgana --voice  # hold SPACE to talk, ESC to exit
```

In-chat: `/pause` and `/resume` toggle all proactive behavior (kill switch);
`/quit` exits. Your data lives in `data/` — all human-readable:
`memory.md` (facts), `tasks.json`, `notices.json`, `audit.log`, `notes/`.
