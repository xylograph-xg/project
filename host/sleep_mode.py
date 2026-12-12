"""Host sleep control. Only Stats' own signed helper changes the fans."""
import argparse
from datetime import datetime, timedelta
import fcntl
import json
import os
import plistlib
import re
import subprocess
import time
from pathlib import Path

from discovery import capacity
from discovery.sources import ROOT, save
from discovery.report import register
from discovery.queue import TZ

HOME = ROOT / "live"
APP = "/Applications/Stats.app"
DOMAIN = "eu.exelban.Stats"
KEYS = ("Sensors_speed", "fan_0_mode", "fan_0_speed", "fan_1_mode", "fan_1_speed")
TARGET = 1700
START_HOUR = 2
END_HOUR = 12


def next_end(timestamp):
    now = datetime.fromtimestamp(timestamp, TZ)
    end = now.replace(hour=END_HOUR, minute=0, second=0, microsecond=0)
    if now >= end:
        end += timedelta(days=1)
    return int(end.timestamp())


def deadline(data, path):
    if "expires_at" in data:
        return data["expires_at"]
    return next_end(path.stat().st_mtime)


def sleep_timer(action="install"):
    from host import configure_login_item
    label = "local.host.sleep-noon"
    path = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    script = Path(__file__).resolve()
    settings = dict(Label=label, ProgramArguments=["/usr/bin/python3", str(script), "expire"],
                    StartCalendarInterval=dict(Hour=END_HOUR, Minute=0),
                    KeepAlive=dict(SuccessfulExit=False), ThrottleInterval=60,
                    RunAtLoad=True, WorkingDirectory=str(script.parent),
                    StandardErrorPath=str(HOME / "host-error.log"))
    legacy = settings.copy()
    settings.update(ProgramArguments=["/usr/bin/python3", str(script), "schedule"],
                    StartCalendarInterval=[dict(Hour=h, Minute=0) for h in (START_HOUR, END_HOUR)])
    if action == "uninstall":
        if not (HOME / "sleep.json").exists():
            return configure_login_item(action, path, settings)
        # Finish restoring an active session after uninstalling the research service.
        settings, legacy = legacy, settings
    # Only migrate exact versions previously generated here, never a custom job.
    if path.exists():
        raw = path.read_bytes()
        known = [legacy]
        for version in (legacy, settings):
            old = dict(version, StartInterval=60)
            del old["KeepAlive"], old["ThrottleInterval"]
            known.append(old)
        for prior in known:
            if raw == plistlib.dumps(prior):
                configure_login_item("uninstall", path, prior)
                try:
                    return configure_login_item("install", path, settings)
                except Exception:
                    if path.exists() and path.read_bytes() == plistlib.dumps(settings):
                        configure_login_item("uninstall", path, settings)
                    configure_login_item("install", path, prior)
                    raise
    return configure_login_item("install", path, settings)


def run(*args, timeout=8):
    return subprocess.check_output(args, text=True, timeout=timeout, stderr=subprocess.PIPE).strip()


def fans():
    raw = run(capacity.SMC, "fans")
    result = []
    for index, block in re.findall(r"(?ms)^(\d+): Fan [^\n]+\n(.*?)(?=^\d+: Fan |\Z)", raw):
        def rpm(label):
            return int(float(re.search(r"(?m)^" + label + r" speed: (-?[\d.]+)", block)[1]))
        mode = re.search(r"(?m)^Mode: (\w+)", block)[1]
        if mode not in ("forced", "automatic") or int(index) != len(result) or not rpm("Minimal") <= TARGET <= rpm("Maximum"):
            raise ValueError("不支持的风扇配置")
        result.append(dict(actual=rpm("Actual"), target=rpm("Target"), manual=mode == "forced"))
    if len(result) != 2:
        raise ValueError("未识别到两台风扇")
    return result


def prefs():
    raw = subprocess.check_output(["/usr/bin/defaults", "export", DOMAIN, "-"], timeout=5)
    values = plistlib.loads(raw)
    return {key: values.get(key) for key in KEYS}


def write(values):
    current = prefs()
    for key in KEYS:
        value = values[key]
        if current[key] == value:
            continue
        if value is None:
            run("/usr/bin/defaults", "delete", DOMAIN, key)
        elif key == "Sensors_speed":
            run("/usr/bin/defaults", "write", DOMAIN, key, "-bool", str(bool(value)).lower())
        else:
            run("/usr/bin/defaults", "write", DOMAIN, key, "-int", str(int(value)))
    if prefs() != values:
        raise ValueError("Stats 未保存风扇设置")


def reload_stats(values):
    # A normal termination lets Stats release manual mode. Never force-kill it.
    run("/usr/bin/swift", "-e", '''
import AppKit
let apps = NSRunningApplication.runningApplications(withBundleIdentifier:"eu.exelban.Stats")
guard apps.allSatisfy({ $0.bundleURL?.path == "/Applications/Stats.app" }) else { exit(1) }
for app in apps {
    guard app.terminate() else { exit(2) }
    let end = Date().addingTimeInterval(6)
    while !app.isTerminated && Date() < end { RunLoop.current.run(until:Date().addingTimeInterval(0.1)) }
    if !app.isTerminated { exit(3) }
}
''', timeout=30)
    try:
        write(values)
    finally:
        # Keep menu-bar popovers available without taking focus.
        run("/usr/bin/open", "-g", APP)


def desired(speeds):
    return dict(Sensors_speed=True, fan_0_mode=int(bool(speeds[0])), fan_0_speed=speeds[0],
                fan_1_mode=int(bool(speeds[1])), fan_1_speed=speeds[1])


def matches(rows, speeds):
    return all(row["manual"] == bool(speed) and (not speed or row["target"] == speed)
               for row, speed in zip(rows, speeds))


def apply(speeds):
    reload_stats(desired(speeds))
    stable = 0
    for _ in range(60):
        time.sleep(.5)
        rows = fans()
        if matches(rows, speeds) and all(
            r["actual"] > 0 and (not speed or abs(r["actual"] - speed) <= 30)
            for r, speed in zip(rows, speeds)
        ):
            stable += 1
            if stable == 2:
                return
        else:
            stable = 0
    raise ValueError("Stats 未应用两台风扇的目标转速")


def state():
    path = HOME / "sleep.json"
    try:
        with path.open() as session:
            data = json.load(session)
            due = data.get("expires_at")
            if due is None:
                due = next_end(os.fstat(session.fileno()).st_mtime)
    except FileNotFoundError:
        data = None
    rows = fans()
    info = "双风扇 " + " / ".join((str(r["actual"]) if r["actual"] > 0 else "—") for r in rows) + " 转/分"
    if data:
        if not matches(rows, data["quiet"]):
            info += " · 设置未生效，请关闭后重试"
        elif any(r["actual"] <= 0 for r in rows):
            info += " · 转速待核对"
        elif any(r["actual"] > 2000 for r in rows):
            info += " · 实测超出 2000"
        else:
            info += " · 已限速"
    detail = f"{info} · 睡眠目标约 {TARGET} 转/分 · 每日 {START_HOUR:02d}:00–{END_HOUR:02d}:00"
    if data:
        when = datetime.fromtimestamp(due, TZ).strftime("%m-%d %H:%M")
        return dict(enabled=True, detail=f"{detail} · {when} 自动关闭", expires_at=due)
    return dict(enabled=False, detail=detail)


def restore(data):
    if not matches(fans(), data["original"]):
        apply(data["original"])
    write(data["prefs"])
    if not matches(fans(), data["original"]):
        raise ValueError("原转速尚未恢复")
    (HOME / "sleep.json").unlink()


def change(enable, *, only_if_due=False):
    path = HOME / "sleep.json"
    with (HOME / "sleep.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        now = datetime.fromtimestamp(time.time(), TZ)
        if not enable and not only_if_due and in_window(now):
            record_start_day(now)
        return change_locked(enable, path, only_if_due=only_if_due)


def change_locked(enable, path, *, only_if_due=False):
    if enable == path.exists():
        return
    if not enable:
        data = json.loads(path.read_text())
        if only_if_due and time.time() < deadline(data, path):
            return
        restore(data)
        return True
    peak = capacity.sample()["peak"]
    if peak is None or peak >= capacity.QUIET_CEILING:
        raise ValueError("请等温度低于 90°C 再开启")
    run("/usr/bin/codesign", "--verify", "--strict", "-R=anchor apple generic and identifier \"eu.exelban.Stats\" and certificate leaf[subject.OU] = \"RP2S87B72W\"", APP)
    run("/usr/bin/pgrep", "-x", "Stats")
    original = [r["target"] if r["manual"] else 0 for r in fans()]
    if any(speed and not 1000 <= speed <= 3625 for speed in original):
        raise ValueError("当前风扇目标读数不稳定，请稍后重试")
    quiet = [min(speed or TARGET, TARGET) for speed in original]
    data = dict(original=original, quiet=quiet, prefs=prefs(), expires_at=next_end(time.time()))
    save(path, json.dumps(data).encode())
    try:
        apply(quiet)
    except Exception as error:
        try:
            restore(data)
        except Exception:
            raise ValueError("切换中断，请关闭睡眠以恢复原设置") from error
        raise ValueError("Stats 未应用限速，已恢复原设置") from error


def expire():
    if (HOME / "sleep.json").exists() and change(False, only_if_due=True):
        register()


def in_window(now):
    return now.hour >= START_HOUR and (END_HOUR == 0 or now.hour < END_HOUR)


def record_start_day(now):
    save(HOME / "sleep-start-day", now.date().isoformat().encode())


def schedule():
    path = HOME / "sleep.json"
    with (HOME / "sleep.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.exists() and change_locked(False, path, only_if_due=True):
            register()
        now = datetime.fromtimestamp(time.time(), TZ)
        if not in_window(now):
            return
        marker = HOME / "sleep-start-day"
        if marker.exists() and marker.read_text() == now.date().isoformat():
            return
        change_locked(True, path)
        record_start_day(now)
        register()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("status", "on", "off", "expire", "schedule"))
    args = parser.parse_args(argv)
    try:
        if args.action in ("expire", "schedule"):
            if args.action == "schedule":
                schedule()
            else:
                expire()
            raise SystemExit(0)
        if args.action != "status":
            if args.action == "on":
                sleep_timer()
            try:
                change(args.action == "on")
            finally:
                register()
        print(json.dumps(state(), ensure_ascii=False))
    except (OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        if args.action in ("expire", "schedule"):
            import sys
            print(f"睡眠定时切换失败，将在下次检查时重试：{type(exc).__name__} {exc}", file=sys.stderr)
            raise SystemExit(1)
        print(json.dumps(dict(enabled=(HOME / "sleep.json").exists(),
                              detail=str(exc) if isinstance(exc, ValueError) else "请检查 Stats 是否运行及风扇控制权限",
                              failed=True), ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    os.umask(0o077)
    main()
