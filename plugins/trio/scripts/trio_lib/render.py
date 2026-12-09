"""The text trio hands back, the same from the MCP tools and the command line."""

import time

from . import jobs, peers, store

ANSWER_LIMIT = 60_000


def job_text(job) -> tuple[str, bool]:
    """A job as (text for the caller, whether it is an error)."""
    tag = f"j{job['id']}"
    peer = job["peer"]
    if job["status"] == "done":
        answer = job["answer"] or ""
        if len(answer) > ANSWER_LIMIT:
            path = store.job_dir(job["id"]) / "answer.md"
            answer = (
                answer[:ANSWER_LIMIT] + f"\n\n[cut here: the full answer is in {path}]"
            )
        took = int(job["ended"] - (job["started"] or job["created"]))
        foot = f"-- {peer}, job {tag}, {took}s"
        if job["thread"]:
            foot += (
                f', thread "{job["thread"]}" (pass the same thread and cwd to continue)'
            )
        return f"{answer}\n\n{foot}", False
    if job["status"] == "failed":
        return f"job {tag} ({peer}) failed: {job['error']}", True
    if job["status"] == "cancelled":
        return f"job {tag} ({peer}) was cancelled", True
    ran = int(time.time() - job["created"])
    text = f'job {tag} ({peer}) is still running after {ran}s. Call wait with job "{tag}" for its answer.'
    if job["writes"]:
        text += f" Until it ends, don't change files in {job['root']} yourself."
    return text, False


def board_text(rows, room: str) -> str:
    if not rows:
        return f"No messages on the board for {room}."
    lines = [f"Board for {room}:"]
    for row in rows:
        when = time.strftime("%H:%M", time.localtime(row["ts"]))
        to = "" if row["recipient"] == "all" else f" -> {row['recipient']}"
        lines.append(f"#{row['id']} {when} {row['sender']}{to}: {row['text']}")
    lines.append(f"(pass after={rows[-1]['id']} to see only newer messages)")
    return "\n".join(lines)


def jobs_text(rows) -> str:
    if not rows:
        return "No jobs."
    lines = []
    for job in rows:
        mode = "write" if job["writes"] else "read"
        age = int((job["ended"] or time.time()) - job["created"])
        lines.append(
            f"j{job['id']} {job['status']} {job['caller']} -> {job['peer']} ({mode}) "
            f"{age}s in {job['root']}: {job['summary']}"
        )
    return "\n".join(lines)


def peers_text(conn, me: str) -> str:
    roster = peers.roster()
    lines = [f"You are {me}." if me in roster else f"You are {me}, outside the trio."]
    lines.append("The other coding agents on this machine, reachable with ask:\n")
    for name, cfg in roster.items():
        if name == me:
            continue
        lines.append(
            f"{name}: {cfg['label']}, the {cfg['role']}.\n  Hand it: {cfg['hand_it']}"
        )
    if me in roster:
        lines.append(
            f"\nYour own part: the {roster[me]['role']}. {roster[me]['hand_it']}"
        )
    lines.append("\nRules:")
    lines += [f"{n}. {rule}" for n, rule in enumerate(peers.RULES, 1)]
    jobs.reap(conn)
    active = conn.execute(
        f"SELECT * FROM jobs WHERE {jobs.ACTIVE} ORDER BY id"
    ).fetchall()
    lines.append("\nRunning now:" if active else "\nNothing is running now.")
    if active:
        lines.append(jobs_text(active))
    return "\n".join(lines)
