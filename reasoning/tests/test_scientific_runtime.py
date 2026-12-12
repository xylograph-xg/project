"""Short synthetic checks for the production numerical and certificate paths."""
import hashlib
import os
import subprocess
import sys

import numpy as np
import pytest

from donor_window import five_gates
from research_paths import ROOT
import quenching_bounds
from quenching_study import diffusion_certificate
from theory_lab.box_search import search_boxes
from theory_lab.npb_gated_witness import History
from theory_lab.npb_walks import parse_block
from theory_lab.receipt_status import review
from theory_lab.spectral_width_ranking import NAMES, fit_width, shape, shape_jacobian
from theory_lab.triplet_identifiability import integrated_signal
from theory_lab.window_deletion import subdivide


def test_box_budget_preserves_both_children_and_unresolved_status():
    root = np.array([[0.], [1.]])
    states = list(search_boxes(root, 3, 0.01, lambda lo, hi: lo[0], 1., float))
    count, lower, active, _, status = states[-1]
    assert (count, lower, active) == (2, 0., 2)
    assert status == dict(done=False, stop_reason="budget_exhausted")
    assert not review(dict(done=True, active_boxes=2, lower=0., upper=1., target_gap=.01))["gap_met"]


def test_box_search_improves_witness_and_stops_at_gap():
    root = np.array([[0.], [1.]])
    states = list(search_boxes(root, 12, .125, lambda lo, hi: lo[0], 1., float, lambda x: x[0]))
    count, lower, active, best, status = states[-1]
    assert status["done"] and not active
    assert count == 6 and best - lower == .125
    with pytest.raises(ArithmeticError):
        list(search_boxes(root, 2, .01, lambda lo, hi: 2., 1., float))


def test_subdivision_resumes_from_pending_leaves(monkeypatch):
    import sqlite3

    db = sqlite3.connect(":memory:")
    db.execute("create table cells(sample,id,lo,hi,result,k,klo,khi,primary key(sample,id))")
    monkeypatch.setattr(subdivide, "exact", lambda *args: np.ones(3))
    monkeypatch.setattr(subdivide, "lifetime", lambda *args: 1.)
    monkeypatch.setattr(subdivide, "choose_split", lambda *args: 0)
    monkeypatch.setattr(subdivide, "rate_bound", lambda *args: None)
    args = db, None, subdivide.names[0], [10., 11.], None
    partial = subdivide.run_one(*args, max_nodes=1)
    assert not partial["done"] and partial["results"]["pending"]["nodes"] == 2
    monkeypatch.setattr(subdivide, "rate_bound", lambda *args: [1., 2.])
    final = subdivide.run_one(*args, max_nodes=2)
    assert final["done"] and final["results"]["excluded"]["fraction_of_root"] == 1
    db.close()


def test_unresolved_infinite_tail_stays_unresolved(monkeypatch):
    monkeypatch.setattr(diffusion_certificate, "labels", lambda a,b: [0] if not a else [1])
    records, visited = diffusion_certificate.classify(max_depth=3)
    assert visited == 15
    assert [row["classes"] for row in records if row["D"][1] is None] == [[0]]
    with pytest.raises(ArithmeticError, match="budget"):
        diffusion_certificate.classify(max_boxes=1)


def test_offset_without_finite_bracket(monkeypatch):
    monkeypatch.setattr(five_gates, "tail_bound", lambda *args: {"spread": 1.})
    with pytest.raises(ArithmeticError):
        five_gates.offset_threshold([{"high_graphic": 1.}])


def test_optics_cache_isolation_and_changed_input(tmp_path, monkeypatch):
    file = tmp_path / "nk_library.csv"
    file.write_bytes(b"Wavelength (nm),value\n405,x\n")
    monkeypatch.setenv("QUENCHING_INPUTS", str(tmp_path))
    monkeypatch.setattr(quenching_bounds, "NK_SHA256", hashlib.sha256(file.read_bytes()).hexdigest())
    quenching_bounds.optical_constants()[405]["value"] = "other"
    assert quenching_bounds.optical_constants()[405]["value"] == "x"
    file.write_bytes(b"Wavelength (nm),value\n405,modified\n")
    with pytest.raises(ValueError, match="changed"):
        quenching_bounds.optical_constants()


def test_quadrature_resolves_early_peak():
    areas, error = integrated_signal(lambda t: np.exp(-t*np.array([1., 5000.])), tolerance=1e-11)
    assert error <= 1e-11
    np.testing.assert_allclose(areas, [1., .0002], rtol=1e-11)


def test_batch_gate_matches_scalar_across_knots():
    model = History(np.array([1., 1.1, 1.15, 2., 4.]), .02)
    starts = np.linspace(1., 3., 301)
    np.testing.assert_allclose(model.gates(starts), [model.gate(t) for t in starts], atol=1e-14)


@pytest.mark.parametrize("name", NAMES)
def test_width_jacobian_and_fit(name):
    grid = np.linspace(440., 560., 101)
    params = np.array([493., 25., 1.] + ([.28] if name == NAMES[2] else []))
    jac = shape_jacobian(name, grid, *params)
    for col, step in enumerate(1.e-5*np.eye(len(params))):
        approx = (shape(name, grid, *(params+step)) - shape(name, grid, *(params-step)))/2.e-5
        np.testing.assert_allclose(jac[:, col], approx, atol=1.e-8)
    assert fit_width(name, grid, shape(name, grid, *params), 20.) == pytest.approx(25.)


def test_simulation_block_rejects_malformed_rows():
    assert parse_block(b"1 2\n3 4\n", 2, 2).sum() == 10
    for raw in (b"1\n2 3 4\n", b"1 nan\n3 4\n"):
        with pytest.raises(ValueError):
            parse_block(raw, 2, 2)


def test_optimized_interpreter_cannot_issue_certificates():
    result = subprocess.run([sys.executable, "-O", "-m", "theory_lab.npb_step_flux", "--help"],
                            capture_output=True, text=True)
    assert result.returncode and "without -O" in result.stderr


def test_scientific_modules_import_without_inputs(tmp_path):
    # A separate interpreter isolates global plotting and interval arithmetic settings.
    modules = [".".join(p.relative_to(ROOT).with_suffix("").parts)
               for directory in ("donor_window", "quenching_study", "theory_lab", "transport_inference")
               for p in sorted((ROOT/directory).rglob("*.py"))
               if not p.is_symlink() and not p.name.startswith(("test_", "__init__"))]
    assert "donor_window.five_gates" in modules
    env = dict(os.environ, PROCESS_ROOT=str(tmp_path), REASONING_OUT=str(tmp_path/"missing"),
               MPLBACKEND="Agg")
    subprocess.run([sys.executable, "-c", "import importlib,sys; list(map(importlib.import_module,sys.argv[1:]))",
                    *modules], cwd=ROOT, env=env, check=True, timeout=90)
    assert not (tmp_path/"missing").exists()
