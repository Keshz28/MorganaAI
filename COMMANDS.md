# MORGANA — Command Reference

Just say **"Morgana,"** then your command — all in one breath. No need to say
"wake up" first. Every command must **start with her name** so she knows you're
talking to her.

- Commands in `code with monospace` are **typed** in her window (not spoken).
- Anything marked **🔒 GATE** asks for your approval before it acts.

---

## Starting & Waking Her

She **auto-starts when you log in**. To start manually, double-click
**`Morgana.bat`** on your desktop.

| Say / Do | What happens |
|---|---|
| **"Morgana, &lt;your command&gt;"** | One breath — she answers straight away. |
| **"Wake up, Morgana"** | She replies *"Yes, sir?"* then listens (the slower two-step way). |
| `Ctrl + Alt + M` | Stop her listening (exit standby). |

---

## Tasks & Reminders

| Say | What happens |
|---|---|
| **"Morgana, remind me to call the bank at 5pm"** | Adds a reminder with a due time. |
| **"Morgana, add a task to renew my domain"** | Adds a to-do. |
| **"Morgana, what's on my list?"** | Reads your open tasks. Also: *"what's due today?"* |
| **"Morgana, mark task 3 as done"** | Completes a task by its number. |

---

## Notes

Your notes live in **`data\notes\`** — drop any `.md` or `.txt` files there.

| Say | What happens |
|---|---|
| **"Morgana, what do my notes say about the wifi password?"** | Searches your notes and answers. |
| **"Morgana, search my notes for the Q3 budget"** | Finds matching lines across your notes. |

---

## System & Status

| Say | What happens |
|---|---|
| **"Morgana, status report"** | CPU, memory, disk, battery. Also: *"how's the system?"* |

---

## Memory (she remembers you)

| Say | What happens |
|---|---|
| **"Morgana, remember that I prefer morning meetings"** | Stores a durable fact — survives restarts. |
| **"Morgana, what do you know about me?"** | Recalls stored facts. |
| **"Morgana, forget my meeting preference"** 🔒 GATE | Deletes a fact — asks you to confirm first. |

---

## Proactive Notices

She surfaces reminders, low battery, disk warnings & new jobs on her own —
quietly, when they matter.

| Say | What happens |
|---|---|
| **"Morgana, what did you notice?"** | Lists anything she's holding for you. |
| **"Morgana, dismiss notice 2"** | Clears one. Or: *"clear all notices."* |

---

## Job Hunting

She watches open job boards and alerts you to new IT / freelance roles
automatically.

| Say | What happens |
|---|---|
| **"Morgana, any new IT jobs?"** | Lists jobs on her radar. Also: *"show me IT jobs."* |
| **"Morgana, tell me about job 2"** | Full details + the link for that job. |

---

## Applying for Jobs

| Say / Do | What happens |
|---|---|
| **"Morgana, draft an application to careers@acme.com for the Frontend role"** | Writes it, shows you — does **not** send. |
| **"Morgana, apply to careers@acme.com for the Backend role"** 🔒 GATE | Drafts & asks approval, then sends with your resume attached. |
| `y` (in her window) | Approve the send when the gate asks. Type `n` to cancel. |
| **"Morgana, how are my applications going?"** | What she's sent, and any replies. |

---

## Controls

| Type / Do | What happens |
|---|---|
| `/pause` | Kill switch — stop all proactive behavior. She still talks. |
| `/resume` | Turn proactive behavior back on. |
| `/quit` | Shut her down. |
| Open **http://127.0.0.1:7770** | Her face & chat page — you can also type to her there. |

---

## Good to Know

- **Approvals** (deleting a fact, sending an email) appear in **Morgana's
  console window** — keep it visible and type `y` to approve.
- Only files in **`data\documents\`** get attached to job applications
  (README / placeholder files are ignored automatically).
- Settings you can tune live in **`config.yaml`** — voice, quiet hours, job
  keywords, and her brain's speed (`haiku` = fast, `sonnet` = smart).

---

*MORGANA · NEURAL MESH ONLINE · ALL SYSTEMS NOMINAL*
