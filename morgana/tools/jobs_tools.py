"""Job tools — let Morgana answer questions about the jobs the radar found.

Read-only: these surface what's already in data/jobs.json. Applying to a job
is a separate, gated tool (Stage 3, tools/apply.py).
"""

from .. import jobs as jobs_mod


def tools(config: dict):
    from . import Tool

    def list_jobs(limit: int = 8) -> str:
        stored = jobs_mod.load_stored(config)
        if not stored:
            return "No IT jobs found yet — the radar will surface new ones as they post."
        limit = max(1, min(int(limit or 8), 25))
        lines = []
        for i, j in enumerate(stored[:limit], 1):
            loc = j.get("location", "Remote")
            lines.append(f"{i}. {j['title']} @ {j['company'] or j['source']} ({loc}) [{j['source']}]")
        more = f"\n(+{len(stored) - limit} more — ask for a higher limit)" if len(stored) > limit else ""
        return "\n".join(lines) + more

    def job_details(number: int) -> str:
        stored = jobs_mod.load_stored(config)
        n = int(number)
        if n < 1 or n > len(stored):
            return f"There's no job #{n}. Say 'list jobs' to see the current numbers."
        j = stored[n - 1]
        return (
            f"#{n}: {j['title']}\n"
            f"Company: {j['company'] or '(not stated)'}\n"
            f"Location: {j.get('location', 'Remote')}\n"
            f"Source: {j['source']}  |  Posted: {j.get('date') or 'recent'}\n"
            f"Link: {j['url']}\n"
            f"Tags: {', '.join(j.get('tags', [])) or '(none)'}\n\n"
            f"{j.get('snippet', '')}"
        )

    return [
        Tool(
            name="list_jobs",
            description=(
                "List the IT/freelance jobs already collected by Morgana's job radar "
                "(pulled from open job boards and stored locally — no web browsing "
                "needed). ALWAYS use this for any question about job listings, IT jobs, "
                "openings, opportunities, or 'anything I could apply to' — the jobs are "
                "already here, ready to read. Newest first, numbered; the number feeds "
                "job_details."
            ),
            schema={"limit": int},
            func=list_jobs,
        ),
        Tool(
            name="job_details",
            description=(
                "Show full details for one job by its number from list_jobs — company, "
                "location, link, tags, and description. Use when the user asks to know "
                "more about a specific job."
            ),
            schema={"number": int},
            func=job_details,
        ),
    ]
