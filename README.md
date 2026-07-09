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

Morgana auto-starts at Windows login (minimized) in wake-word standby, and
her face — your own MORGANA HUD design, served from `design-src/` — opens at
http://127.0.0.1:7770. Typing in its console talks to the same brain; spoken
conversations stream into its log. (The face needs internet once per load,
for React from a CDN; Morgana herself doesn't care.) Just talk:

- **"Morgana, what's on my list?"** — one breath, she answers directly
- **"Wake up, Morgana."** → *"Yes, sir?"* → your command
- Exit standby: **Ctrl+Alt+M** (in the Morgana window or globally)

Manual starts:

```powershell
python -m morgana          # text (replies still spoken aloud)
python -m morgana --voice  # hold SPACE to talk, ESC to exit
python -m morgana --wake   # open-mic standby (what auto-start runs)
```

**Job hunting:** she watches open job boards (RemoteOK, Remotive, Arbeitnow)
for new IT/freelance roles and surfaces them proactively. Ask "Morgana, any
IT jobs?" / "tell me about job 2". To apply: "Morgana, apply to
jobs@company.com for the Frontend role" — she drafts it, shows you, and only
sends (with your resume from `data/documents/`) after you approve. Email
needs a Gmail App Password in `.env` (GMAIL_ADDRESS + GMAIL_APP_PASSWORD);
job alerts work without it.

Only one Morgana runs at a time (a single-instance lock guards it). If the
face page ever shows stale answers, a duplicate is running — close it/reboot.

In-chat: `/pause` and `/resume` toggle all proactive behavior (kill switch);
`/quit` exits. Your data lives in `data/` — all human-readable:
`memory.md` (facts), `tasks.json`, `notices.json`, `audit.log`, `notes/`.
Auto-start lives at `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Morgana.bat`
— delete that file to stop her launching at login.
