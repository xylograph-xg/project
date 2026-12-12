"""Describe an interrupted worker turn without admitting its unfinished artifacts."""
import json
import os
from pathlib import Path
from uuid import UUID

import research_control as ctrl


def records(path):
    with path.open("rb") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except (UnicodeError, ValueError):
                continue  # A killed process can leave a partial final line.
            if isinstance(event, dict):
                yield event


def observed_usage(thread, prompt, sessions):
    """Match a single rollout turn by thread and exact submitted text. Never sum snapshots."""
    matches = list(sessions.glob(f"*/*/*/*-{thread}.jsonl"))
    if len(matches) != 1:
        return None
    active = None
    expected = prompt.strip()
    matched = set()
    latest = {}
    for event in records(matches[0]):
        data = event.get("payload", {})
        kind = event.get("type")
        if not isinstance(data, dict):
            continue
        if kind == "event_msg" and data.get("type") == "task_started":
            active = data.get("turn_id")
        elif kind == "response_item" and data.get("role") == "user" and active:
            if any(isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"].strip() == expected
                   for part in data.get("content", [])):
                matched.add(active)
        elif kind == "token_usage_record" and data.get("thread_id") == thread and data.get("turn_id") in matched:
            latest[data["turn_id"]] = data.get("turn_token_usage")
        elif kind == "event_msg" and data.get("type") in ("task_complete", "turn_aborted"):
            active = None
    if len(matched) == 1:
        turn = matched.pop()
        if latest.get(turn):
            return {"turn_id": turn, "latest_turn_token_usage": latest[turn]}
    return None


def snapshot(batch, job, turn, cause, sessions=None):
    errors = []
    commands = 0
    thread = None
    events = turn / "events.jsonl"
    if events.is_file():
        for event in records(events):
            kind = event.get("type")
            if kind == "thread.started":
                try:
                    thread = str(UUID(str(event.get("thread_id"))))
                except ValueError:
                    pass
            elif kind == "item.completed":
                commands += event.get("item", {}).get("type") == "command_execution"
            elif kind in ("error", "turn.failed"):
                message = str(event.get("error") or event.get("message") or "").lower()
                if "usage limit" in message or "insufficient_quota" in message:
                    errors.append("quota_exhausted")
                elif "429" in message or "rate limit" in message:
                    errors.append("rate_limited")
                elif "stream" in message or "reconnect" in message:
                    errors.append("stream_error")
    if cause == "cli_error" and errors:
        cause = errors[-1]
    cwd = (batch / job["workdir"]).resolve()
    files = {}
    for name in (Path(job["result"]).name, "baseline_summary.md", "next-question.md", "verify.py", "disposition.json"):
        file = cwd / name
        if file.is_file() and file.resolve().parent == cwd:
            files[name] = ctrl.digest(file)
    usage = None
    prompt = turn / "prompt.txt"
    if thread and prompt.is_file():
        if sessions is None:
            sessions = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
        try:
            usage = observed_usage(thread, prompt.read_text(), sessions)
        except OSError:
            pass  # Session telemetry can be unavailable even when artifacts survive.
    return dict(id=job["id"], turn=turn.name, cause=cause, thread=thread, completed_commands=commands,
                verified=False, artifacts=files, observed_usage=usage)
