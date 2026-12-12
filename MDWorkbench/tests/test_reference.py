import json
from types import SimpleNamespace

import numpy as np
import pytest

from mdworkbench.analysis import Frames, acf, analyze, msd, orientation, rdf, whole
from mdworkbench.packing import ANGSTROM_PER_NM, composition
from mdworkbench.quantum import choose
from mdworkbench.training import import_course
from mdworkbench.workflow import WATER, execute, production_gate, validate_bundle


def data(coords, length=2.0):
    x = np.array(coords, dtype=float)

    class Atoms:
        masses = np.ones(x.shape[1])

        def __getitem__(self, idx):
            return SimpleNamespace(masses=self.masses[idx])

        def __len__(self):
            return x.shape[1]

    return Frames(
        x,
        np.arange(len(x)),
        np.tile(length, (len(x), 3)),
        SimpleNamespace(atoms=Atoms()),
        {},
    )


def test_composition():
    c = composition([0.5, 0.5], [10, 20], 6, "mass_fraction", 1.0)
    assert c["counts"] == [4, 2]
    assert c["actual_mass"] == [0.5, 0.5]
    assert c["cube_nm"] ** 3 == pytest.approx(80 / 602.214076)
    assert composition([1, 1], [10, 20], 5, "number_ratio", 1.0)["counts"] == [3, 2]
    assert composition([0.8, 0.2], [1, 2], 10, "mole_fraction", 1.0)["counts"] == [8, 2]
    assert 1.25 * ANGSTROM_PER_NM == 12.5
    with pytest.raises(ValueError):
        composition([80, 20], [1, 2], 10, "mass_fraction", 1)


def test_rdf_and_distance():
    f = data([[[0, 0, 0], [1.8, 0, 0]]])
    assert rdf(f, [0, 1], [0, 1], [0, 0.5], True)[0] == pytest.approx(
        8 / (4 * np.pi * 0.5**3 / 3)
    )
    assert analyze(f, {"analysis": "distances", "selection": [0], "other": [1]})[
        "values"
    ][0] == pytest.approx([0.2])
    for homogeneous, edges in [(False, [0, 0.5]), (True, [0, 1.1])]:
        with pytest.raises(ValueError):
            rdf(f, [0], [1], edges, homogeneous)


def test_msd_and_diffusion():
    f = data([[[x, 0, 0]] for x in [1.7, 1.9, 0.1, 0.3]])
    assert msd(f, [0])["msd_nm2"] == pytest.approx([0, 0.04, 0.16, 0.36])
    # Ensemble of all 3-step 1D walks has exact MSD = lag * step².
    import itertools

    steps = np.array(list(itertools.product([-0.2, 0.2], repeat=3))).T
    x = np.zeros((4, 8, 3))
    x[1:, :, 0] = np.cumsum(steps, axis=0) % 2
    d = msd(data(x), np.arange(8), [1, 3], (0,))
    assert d["D_nm2_ps"] == pytest.approx(0.02)


def test_whole_orientation_shape():
    x = np.array([[1.9, 0, 0], [0.1, 0, 0], [0.1, 0.2, 0]])
    p = whole(x, np.array([2, 2, 2]), [(0, 1), (1, 2)])
    assert p[2] == pytest.approx([2.1, 0.2, 0])
    assert orientation(p[None], [0, 0, 1], "plane_normal")["P2"] == [1.0]
    assert orientation(p[None, :2], [0, 0, 1], "axis")["P2"] == [-0.5]
    with pytest.raises(ValueError):
        whole(x, np.ones(3), [])
    f = data([x, (x + 0.2) % 2])
    for k in ("rmsd", "rmsf"):
        assert (
            np.max(
                analyze(
                    f,
                    {"analysis": k, "selection": [0, 1, 2], "bonds": [[0, 1], [1, 2]]},
                )["values"]
            )
            < 1e-9
        )
    d = analyze(f, {"analysis": "density", "selection": [0, 1, 2]})["values"]
    assert d == pytest.approx([3 / 602.214076 / 8] * 2)


def test_statistics():
    f = data([[[0, 0, 0], [0.2, 0, 0], [1, 1, 1]]])
    for k, val in (("contacts", [2]), ("clusters", [[0, 0, 1]])):
        assert (
            analyze(f, {"analysis": k, "selection": [0, 1, 2], "cutoff_nm": 0.4})[
                "values"
            ]
            == val
        )
    for k in ("profile", "spatial"):
        v = analyze(f, {"analysis": k, "selection": [0, 1, 2], "bins": 4})["values"]
        assert np.mean(v) == pytest.approx(3 / 602.214076 / 8)
    assert 1 <= acf(np.arange(20))["effective_samples"] < 20


def test_sampling():
    x = np.array([[0], [1], [10], [11]])
    idx = [10, 12, 14, 16]
    for s in [
        {"method": "interval", "interval_ps": 2},
        {"method": "random", "count": 2, "seed": 1},
        {"method": "cluster", "count": 2},
        {"method": "frames", "frames": [10, 14]},
    ]:
        result = choose(np.arange(4), x, s, idx)
        assert len(set(result)) == 2
        if s["method"] != "random":
            assert result == [0, 2]


def test_production_closed(tmp_path):
    with pytest.raises(PermissionError):
        production_gate(tmp_path, None)
    (tmp_path / "input").mkdir()
    with pytest.raises(PermissionError):
        execute(tmp_path, False)
    ff = json.loads((WATER / "forcefield.json").read_text())
    with pytest.raises(ValueError, match="依赖"):
        validate_bundle(WATER, ff, json.loads((WATER / "protocol.json").read_text()))


def test_course_import(tmp_path):
    (tmp_path / "class.mdp").write_text("dt = 0.001\n")
    (tmp_path / "water.top").write_text('#include "absent.itp"\n')
    path = import_course(tmp_path, "MDWorkbench 合成导入测试")
    result = json.loads((path / "course.json").read_text())
    assert result["files"][0]["parameters"][0]["meaning"] == "积分步长 ps"
    assert result["files"][1]["includes"][0]["local"] is False
    assert (path / "originals/class.mdp").read_bytes() == (
        tmp_path / "class.mdp"
    ).read_bytes()
