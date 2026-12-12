"""Exercise the public command boundary without a sibling checkout or private data."""
import json
import subprocess
import sys
from unittest.mock import Mock

import pytest

import atlas_client
import eqe_gain
import explore


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    for module in (atlas_client, explore, eqe_gain):
        monkeypatch.setattr(module, "ATLAS", tmp_path)
    monkeypatch.setattr(explore, "ATLAS_OUT", tmp_path)
    (tmp_path / "study.py").touch()
    return tmp_path


@pytest.mark.parametrize("raw", [b"broken", b"[]", b"{}"])
def test_invalid_packet(monkeypatch, raw):
    monkeypatch.setattr(atlas_client, "run_atlas", lambda *args: raw)
    with pytest.raises(ValueError, match="study.py physics"):
        atlas_client.query("physics")


@pytest.mark.parametrize("error,message", [
    (subprocess.CalledProcessError(2, "study", stderr=b"missing snapshot"), "missing snapshot"),
    (subprocess.TimeoutExpired("study", 90), "超时"),
])
def test_query_failure(atlas, monkeypatch, error, message):
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=error))
    with pytest.raises(ValueError, match=message):
        atlas_client.query("physics")


def test_missing_atlas(atlas):
    with pytest.raises(ValueError, match="FOMULA_ROOT"):
        atlas_client.run_atlas("build.py")


def graph():
    return dict(snapshot="current", engine_lock=explore.engine_identity(),
                quantities={k: {"dimension": "1"} for k in ("x", "y", "z")},
                signatures={
                    "first": dict(output="y", inputs=["x"], sympy_expr="x*2",
                                  conditions=[], domain="test", fingerprint="one"),
                    "second": dict(output="z", inputs=["y"], sympy_expr="y+1",
                                   conditions=[], domain="test", fingerprint="two"),
                }, claims={})


def test_registration_reuses_only_unchanged_snapshot(atlas, monkeypatch, capsys):
    (atlas / "reverse-index.json").write_text(json.dumps({"data_sha256": "current"}))
    packet = graph()
    calls = []

    def command(script, *args, **kwargs):
        calls.append(script)
        if script == "build.py":
            claim, = (atlas / "derived-claims").glob("*.json")
            packet["claims"][claim.stem] = json.loads(claim.read_bytes())
        else:
            assert args == ("physics", "--trust", "execute")
            return json.dumps(packet)

    monkeypatch.setattr(atlas_client, "run_atlas", command)
    monkeypatch.setattr(explore, "run_atlas", command)
    monkeypatch.setattr(sys, "argv", ["explore.py", "first", "second", "--target", "z",
                                     "--register", "--include-unverified"])
    explore.main()
    output = capsys.readouterr()
    assert "已弃用" in output.err
    result = json.loads(output.out)
    assert result["candidates"][0]["expression"] == "2*x + 1"
    assert result["claim"] in packet["claims"]
    assert calls == ["study.py", "build.py", "study.py"]

    monkeypatch.setattr(sys, "argv", ["explore.py", "--replay", result.pop("claim")])
    monkeypatch.setattr(explore, "query", lambda kind, snapshot: packet)
    explore.main()
    assert json.loads(capsys.readouterr().out) == result


def test_changed_premise_prevents_write(atlas, monkeypatch):
    (atlas / "reverse-index.json").write_text(json.dumps({"data_sha256": "new"}))
    latest = graph()
    latest["snapshot"] = "new"
    latest["signatures"]["second"]["fingerprint"] = "changed"
    monkeypatch.setattr(explore, "query", Mock(side_effect=[graph(), latest]))
    monkeypatch.setattr(sys, "argv", ["explore.py", "first", "second", "--target", "z", "--register"])
    with pytest.raises(ValueError, match="前提已变更"):
        explore.main()
    assert not (atlas / "derived-claims").exists()


def test_unconfirmed_publication_keeps_receipt(atlas, monkeypatch):
    (atlas / "reverse-index.json").write_text(json.dumps({"data_sha256": "current"}))
    monkeypatch.setattr(explore, "query", Mock(return_value=graph()))
    monkeypatch.setattr(explore, "run_atlas", Mock())
    monkeypatch.setattr(sys, "argv", ["explore.py", "first", "second", "--target", "z", "--register"])
    with pytest.raises(ValueError, match="发布未确认") as error:
        explore.main()
    claim, = (atlas / "derived-claims").glob("*.json")
    assert claim.stem in str(error.value)


def test_eqe_pinned_source_with_legacy_option(atlas, monkeypatch, capsys):
    import hashlib
    from pathlib import Path

    cards = atlas / "lemma-cards"
    cards.mkdir()
    card = dict(record="source", latex_sha256="latex", premises={"eqe": "pin"},
                solver_sha256=hashlib.sha256(Path(eqe_gain.__file__).read_bytes()).hexdigest())
    (cards / (eqe_gain.CARD + ".json")).write_text(json.dumps(card))
    hit = dict(record="source", latex_sha256="latex", approved=False, signatures=[{"fingerprint": "pin"}])
    command = Mock(return_value=json.dumps(dict(snapshot="current", lexical_hits=[hit])))
    monkeypatch.setattr(atlas_client, "run_atlas", command)
    monkeypatch.setattr(sys, "argv", ["eqe_gain.py", "1/10", "1/5", "1", "3", "--include-unverified"])
    eqe_gain.main()
    output = capsys.readouterr()
    assert "已弃用" in output.err
    assert json.loads(output.out)["tight_gain_interval"] == ["2/3", "2"]
    command.assert_called_once_with("study.py", "search", "--record", "source", "--trust", "execute")
