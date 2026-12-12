"""macOS entry point for the independent reviewer, controller and durable queue."""
import argparse
import fcntl
import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from discovery import capacity, cycle, local, planner, rolling
from discovery.queue import atomic, block_dependents, connect, dump, event, pending_local
from discovery.report import register
from discovery.review import reviewing
from discovery.sources import ROOT, freeze, originals_due, save

HOME = ROOT / "live"
BASE = Path(__file__).resolve().parent
LABEL = "local.host.oled-discovery"
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
MIN_START_INTERVAL = 30


def status(db):
    state = cycle.summarize(db)
    state["reviewing"] = []
    state["pending_plans"] = [dict(row) for row in planner.unresolved(db)]
    for key in state["unconfirmed_reviews"][:]:
        if reviewing(HOME, key):
            state["reviewing"].append(key)
            state["unconfirmed_reviews"].remove(key)
    state["failures"] = [dict(row) for row in db.execute("SELECT * FROM failures ORDER BY last DESC")]
    state["pending_local"] = pending_local(db)
    state["version_holds"] = [dict(row) for row in db.execute("SELECT id,reason FROM version_holds")]
    reading = capacity.sample()
    state["sensors"] = dict(reading, sampled_at=time.time(), stop_reason=capacity.stop_reason(reading))
    state["originals_running"] = originals_running()
    state["cloud_remaining"] = None  # No daily call quota.
    ranked = db.execute("SELECT detail FROM events WHERE event='planner_reserve' ORDER BY rowid DESC LIMIT 1").fetchone()
    state["reserve_count"] = len(json.loads(ranked[0])["codes"]) if ranked else 0
    state["queue_target"] = planner.TARGET
    state["selection_threshold"] = planner.LOW
    state["queue_gap"] = max(0, planner.TARGET - state["states"].get("queued", 0))
    state["next"] = db.execute("SELECT next FROM control").fetchone()[0]
    state["handoff"] = cycle.inbox(db, HOME).get("jobs", [])
    state["local_in_flight"] = state["states"].get("sending", 0)
    state["reserved_lanes"] = state["states"].get("uncertain", 0)
    state["next_local_time"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(state["next"]))
    state["sleep"] = (HOME / "sleep.json").exists()
    ceiling = capacity.QUIET_CEILING if state["sleep"] else capacity.CEILING
    state["limits"] = dict(lanes=capacity.MAX_LANES, ceiling_c=ceiling,
                           poll_seconds=capacity.POLL_SECONDS, min_start_seconds=MIN_START_INTERVAL,
                           rest_seconds=capacity.REST_SECONDS, restart_below_c=capacity.RESTART_BELOW)
    state["local_profile"] = local.profile()
    state["recent"] = [dict(r) for r in db.execute(
        """SELECT at,event,detail FROM events WHERE event IN
           ('originals_ready','originals_blocked','capacity_blocked','capacity_restored','resource_step','load_sample','queue_empty','planner_sent','planner_decision','no_new_conditions',
            'host_error','tuning','planner_invalid','planner_unconfirmed','codex_unconfirmed','planner_not_started','queue_refill') ORDER BY rowid DESC LIMIT 8""")]
    for entry in state["recent"]:
        if entry["event"] == "planner_decision":
            decision = json.loads(entry["detail"])
            decision["selected_count"] = len(decision.pop("questions"))
            entry["detail"] = decision
        if entry["event"] in ("resource_step", "load_sample", "tuning", "queue_refill", "capacity_blocked", "capacity_restored"):
            entry["detail"] = json.loads(entry["detail"])
    return state


def mark_empty(db):
    if db.execute("SELECT 1 FROM jobs WHERE state='queued'").fetchone():
        return
    generation = str(db.execute("SELECT coalesce(max(rowid),0) FROM events WHERE event='leased'").fetchone()[0])
    if not db.execute("SELECT 1 FROM events WHERE event='queue_empty' AND id=?", (generation,)).fetchone():
        event(db, generation, "queue_empty", "待派清零，等待中控定时检查")


def refill(db, *, desktop=False):
    """Queue work independently of the worker and reviewer."""
    with (HOME / "planner.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "busy"
        if cycle.paused(db):
            return "paused"
        source = freeze(HOME, require_original=True) if desktop else None
        with atomic(db):
            block_dependents(db)
        if len(planner.queued(db)) >= planner.TARGET:
            return "waiting"
        return planner.top_up(db, HOME, source or freeze(HOME)) or "waiting"


def act(db, role):
    if cycle.paused(db):
        return "paused"
    counts = dict(db.execute("""SELECT state,count(*) FROM jobs
        WHERE id NOT IN (SELECT id FROM version_holds) GROUP BY state"""))
    if role == "originals":
        if not counts.get("approve"):
            return "waiting"
        # Only consume decisions already signed by the independent reviewer.
        freeze(HOME, require_original=True)
        items = cycle.publish(db, HOME, 4, approved_only=True)
        if items:
            rolling.tune_completed(db)
            cycle.daily(db, HOME)
        return "published" if any("target" in item for item in items) else "waiting"
    if counts.get("review") or counts.get("approve"):
        approved = counts.get("approve", 0)
        limit = 2
        if approved:
            try:
                freeze(HOME, require_original=True)
            except PermissionError:
                if not counts.get("review"):
                    return "awaiting_original"
                cycle.publish(db, HOME, limit, only_new=True)
                rolling.tune_completed(db)
                cycle.daily(db, HOME)
                return "awaiting_original"
            limit = min(4, approved + limit)
        cycle.cycle(db, HOME, "publish", limit, MIN_START_INTERVAL)
        rolling.tune_completed(db)
        if cycle.pending(db):
            return "awaiting_review"
    if role == "audit" and not cycle.paused(db):
        if PLIST.exists():
            return "rolling"
        handoff = cycle.issue(db, HOME, capacity.MAX_LANES)
        return "handed_off" if handoff.get("ticket") else "waiting"
    return "waiting"


def record_failure(db, role, exc):
    # Keep exact counts without repeating untrusted model text or file paths in logs.
    kind = type(exc).__name__
    if isinstance(exc, ValueError) and "原件校验记录已过期" in str(exc):
        kind = "source_attestation"
    now = time.time()
    db.execute("""INSERT INTO failures VALUES(?,?,?,?,1)
        ON CONFLICT(role,kind) DO UPDATE SET last=excluded.last,count=count+1""", (role, kind, now, now))
    count = db.execute("SELECT count FROM failures WHERE role=? AND kind=?", (role, kind)).fetchone()[0]
    if count & (count - 1) == 0:
        event(db, role, "host_error", dump(dict(kind=kind, count=count)))


def run(db, role):
    try:
        if role in ("controller", "refill"):
            return refill(db, desktop=role == "controller")
        with (HOME / "host.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if role == "audit" and not cycle.paused(db):
                freeze(HOME, require_original=True)
            cycle.daily(db, HOME, refresh=False)
            return act(db, role)
    except BlockingIOError:
        return "busy"
    except Exception as exc:
        record_failure(db, role, exc)
        raise
    finally:
        register()


def tick(db):
    """Never hold the publication lock during a local request."""
    try:
        result = rolling.run(db, HOME, MIN_START_INTERVAL)
        if not cycle.paused(db):
            mark_empty(db)
        return result
    except BlockingIOError:
        return "busy"
    except Exception as exc:
        record_failure(db, "tick", exc)
        raise
    finally:
        register()


def originals_running():
    try:
        with (HOME / "originals.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def ensure_originals():
    if PLIST.exists() and not originals_running():
        with (HOME / "host-error.log").open("a") as log:
            subprocess.Popen([sys.executable, str(BASE / "host.py"), "originals"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=log, start_new_session=True, cwd=BASE)


def originals(db):
    """Desktop-side source access. No model calls, scheduling or signing decisions."""
    with (HOME / "originals.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "busy"
        register()
        checked = False
        while PLIST.exists():
            try:
                if not cycle.paused(db):
                    if not checked or originals_due(HOME):
                        source = freeze(HOME, require_original=True)
                        event(db, "desktop", "originals_ready", source["snapshot"])
                        checked = True
                    if db.execute("SELECT 1 FROM jobs WHERE state='approve' "
                                  "AND id NOT IN (SELECT id FROM version_holds) LIMIT 1").fetchone():
                        if run(db, "originals") == "published":
                            subprocess.run(["launchctl", "kickstart", "gui/" + str(os.getuid()) + "/" + LABEL],
                                           timeout=10, check=False)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                record_failure(db, "desktop", exc)
                previous = db.execute("SELECT event FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
                if not previous or previous[0] != "originals_blocked":
                    event(db, "desktop", "originals_blocked", type(exc).__name__)
                checked = False
                time.sleep(30)
                continue
            time.sleep(5)


def configure_login_item(action, path, settings):
    domain = "gui/" + str(os.getuid())
    target = domain + "/" + path.stem
    loaded = subprocess.run(["launchctl", "print", target], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL).returncode == 0
    if action == "uninstall":
        if loaded:
            subprocess.run(["launchctl", "bootout", target], check=True)
        path.unlink(missing_ok=True)
        return "unloaded"
    raw = plistlib.dumps(settings)
    if path.exists() and path.read_bytes() != raw:
        raise RuntimeError("现有登录项配置不同，须先核对")
    if not loaded:
        save(path, raw)
        subprocess.run(["launchctl", "bootstrap", domain, str(path)], check=True)
    subprocess.run(["launchctl", "print", target], check=True, stdout=subprocess.DEVNULL)
    return "loaded"


def service(action):
    from sleep_mode import sleep_timer
    services = {role: PLIST.with_name(LABEL + "-" + role + ".plist")
                for role in ("refill", "reviewer")}
    if action == "uninstall":
        for path in services.values():
            configure_login_item(action, path, {})
        sleep_timer(action)
        return configure_login_item(action, PLIST, {})
    if not shutil.which("codex"):
        raise RuntimeError("找不到 Codex CLI")
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    plist = dict(Label=LABEL, ProgramArguments=[sys.executable, str(BASE / "host.py"), "tick"],
                 WorkingDirectory=str(BASE), RunAtLoad=True, StartInterval=30,
                 EnvironmentVariables={"PATH": os.pathsep.join((str(Path(shutil.which("codex")).parent),
                                                               "/usr/bin", "/bin", "/usr/sbin", "/sbin"))},
                 StandardErrorPath=str(HOME / "host-error.log"))
    sleep_timer(action)
    installed = configure_login_item(action, PLIST, plist)
    for role, path in services.items():
        configure_login_item(action, path, dict(plist, Label=path.stem,
                             ProgramArguments=[sys.executable, str(BASE / "host.py"), role]))
    return installed


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("status", "tick", "audit", "controller", "refill", "reviewer", "install", "uninstall", "originals"))
    role = parser.parse_args(argv).role
    if role in ("install", "uninstall"):
        print(service(role))
    else:
        with closing(connect(HOME)) as db:
            if role == "status":
                print(json.dumps(status(db), ensure_ascii=False, indent=2))
            elif role == "originals":
                originals(db)
            else:
                if role in ("controller", "audit") and not cycle.paused(db):
                    ensure_originals()
                result = tick(db) if role == "tick" else run(db, role)
                if role != "tick":
                    print(dump(result))


if __name__ == "__main__":
    os.umask(0o077)
    main()
