"""Regression checks for freezing and linking research records across processes."""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECORDER = HERE.parent / "skills/scientific-inquiry/scripts/record.py"


def call(*args):
    return subprocess.run([sys.executable, str(RECORDER), *map(str, args)],
                          capture_output=True, text=True)


def test_parallel_freeze_and_evidence_binding(tmp_path):
    run = tmp_path / "run"
    protocol = HERE / "rc-example/protocol.json"
    evidence = tmp_path / "raw.txt"
    evidence.write_text("original observation")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: call("freeze", run, protocol), range(4)))
    assert all(r.returncode == 0 for r in results)
    assert len({r.stdout for r in results}) == 1
    digest = results[0].stdout.strip()
    assert json.loads(call("verify", run).stdout)["status"] == "frozen"
    decision = tmp_path / "decision.json"
    decision.write_text(json.dumps(dict.fromkeys(
        ("finding", "evidence", "limits", "decision", "lesson", "next"), "example")))
    wrong = call("record", run, decision, "--against", "another run")
    assert wrong.returncode and not (run / "decision.lock.json").exists()
    args = ("record", run, decision, "--against", digest, "--attach", evidence)
    assert call(*args).returncode == 0
    assert call(*args).returncode == 0
    assert json.loads(call("verify", run).stdout)["status"] == "recorded"
    evidence.write_text("different observation")
    changed = call("verify", run)
    assert changed.returncode and "changed attachment" in changed.stderr
    conflict = call(*args)
    assert conflict.returncode and "conflicting" in conflict.stderr


def test_malformed_protocol_does_not_freeze(tmp_path):
    protocol = tmp_path / "input.json"
    protocol.write_text('{"question": "Incomplete"}')
    result = call("freeze", tmp_path, protocol)
    assert result.returncode and not (tmp_path / "protocol.lock.json").exists()


def test_public_experiment():
    result = subprocess.run([sys.executable, str(HERE / "rc-example/replay.py")],
                            check=True, capture_output=True, text=True)
    observations = json.loads(result.stdout)
    outcomes = {(row["condition"], row["sample_s"]): row["compatible"]
                for row in observations["cases"]}
    assert outcomes == {("unloaded", .005): ["A", "B"], ("unloaded", .2): ["A", "B"],
                        ("loaded", .005): ["B"], ("loaded", .2): ["A", "B"]}
    assert observations["inconsistent_readout"]["compatible"] == []
