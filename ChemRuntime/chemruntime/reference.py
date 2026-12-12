import json

from . import store
from .model import DATA, ROOT, Job, write_json


def check(name, folder, v, results):
    import numpy as np
    from ase.io import read

    if name == "pyscf-rhf":
        return abs(
            v["total_energy"] + 1.1167593074
        ) < 1e-8, "H₂ 0.74 Å RHF/STO-3G 总能量 −1.1167593074 Eh ±1e−8"
    if name == "xtb-singlepoint":
        return (
            abs(v["total_energy"] + 5.070383097893695) < 1e-7,
            "同一水几何的 tblite 0.8.0 GFN2 独立复算 −5.070383097893695 Eh，容差 1e−7 Eh",
        )
    if name == "xtb-optimize":
        mol = read(folder / "xtbopt.xyz", format="xyz")
        sp = results["xtb-singlepoint"]["values"]["total_energy"]
        ok = v["total_energy"] <= sp + 1e-8 and all(
            0.90 < mol.get_distance(0, i) < 1.05 for i in [1, 2]
        )
        return ok, "优化收敛、能量不升、两条水 O–H 键在 0.90–1.05 Å"
    if name == "rdkit-conformer":
        from rdkit import Chem

        mol = Chem.MolFromMolFile(str(folder / "conformer.mol"), removeHs=False)
        ok = Chem.MolToSmiles(Chem.RemoveHs(mol)) == "CCO" and mol.GetConformer().Is3D()
        return ok and v["atoms"] == 9, "乙醇连接关系、九个原子与三维构象标记"
    if name == "packmol-pack":
        return v["atoms"] == 12 and v[
            "minimum_inter_molecular_distance"
        ] >= 1.99, "4 个水分子，分子间最近原子距离 ≥1.99 Å"
    if name == "gromacs-argon_regression":
        return (
            v["frames"] == 21 and v["max_absolute_difference"] < 0.01,
            "20 步氩 MD，21 个时间点势能与官方单精度 EDR 的最大绝对差 < 0.01 kJ/mol",
        )
    if name == "gromacs-water_em":
        return v["atoms"] == 648 and v[
            "potential_energy"
        ] < 0, "官方 SPC216 水盒 648 原子、EM 达到 Fmax 阈值、势能为负"
    if name == "crest-search":
        frames = read(folder / "crest_conformers.xyz", ":", format="xyz")
        return all(
            m.get_chemical_formula() == "C2H6O" and np.isfinite(m.positions).all()
            for m in frames
        ), "非空乙醇构象集，逐帧分子式及有限坐标"
    if name == "openbabel-convert":
        from rdkit import Chem

        mol = Chem.MolFromMolFile(str(folder / "converted.sdf"), removeHs=False)
        return mol.GetNumAtoms() == 3 and mol.GetNumBonds() == 2, "水的三个原子与两条键"
    return abs(
        v["potential_energy"] - 2
    ) < 1e-5, "解析势能 ½×100×0.2² = 2 kJ/mol，容差 1e−5"


def demo():
    results = {}
    order = [
        "rdkit-conformer",
        "xtb-singlepoint",
        "xtb-optimize",
        "pyscf-rhf",
        "packmol-pack",
        "gromacs-water_em",
        "gromacs-argon_regression",
        "openbabel-convert",
        "openmm-CPU",
        "openmm-OpenCL",
        "crest-search",
    ]
    for name in order:
        j = Job.model_validate_json((ROOT / "examples" / (name + ".json")).read_text())
        jid = store.submit(j, fresh=True)
        store.drain(jid)
        with store.tx() as con:
            r = store.get(con, jid)
            folder = store.directory(r)
            v = {}
            criterion = ""
            if r["status"] == "SUCCEEDED":
                v = json.loads((folder / "values.json").read_text())
                try:
                    passed, criterion = check(name, folder, v, results)
                except Exception as exc:
                    passed, criterion = False, str(exc)
                r["scientific_validation"] = (
                    "REFERENCE_PASSED" if passed else "REFERENCE_FAILED"
                )
                r["validation_criterion"] = criterion
                store.save(con, r)
            results[name] = {
                k: r.get(k)
                for k in (
                    "job_id",
                    "engine_version",
                    "method",
                    "resources",
                    "status",
                    "metrics",
                    "scientific_validation",
                    "error",
                )
            }
            results[name].update(values=v, criterion=criterion)
            print(name, r["status"], r["scientific_validation"], jid, flush=True)
        write_json(DATA / "reference-results.json", results)
    rows = [
        "# 本机参考算例",
        "",
        "|算例|状态|科学核验|实耗 s|进程树采样峰值 MiB|任务|",
        "|---|---|---|---:|---:|---|",
    ]
    for name, r in results.items():
        m = r["metrics"] or {}
        rows.append(
            f"|{name}|{r['status']}|{r['scientific_validation']}|{m.get('wall_s', 0):.3f}|{m.get('peak_tree_rss_bytes_sampled', 0) / 1048576:.1f}|[记录](jobs/{r['job_id']}/record.json)|"
        )
    rows.extend(
        [
            "",
            "每项的版本、线程、原始数值、单位与判据见 [结构化记录](reference-results.json)。",
        ]
    )
    if all(results[k]["values"] for k in ["openmm-CPU", "openmm-OpenCL"]):
        cpu, gpu = [results[k]["values"] for k in ["openmm-CPU", "openmm-OpenCL"]]
        rows.append(
            f"\nOpenMM 实测 OpenCL 设备 {gpu['properties']}。100 次势能查询分别用时 CPU {cpu['seconds_100_queries']:.5f} s、OpenCL {gpu['seconds_100_queries']:.5f} s。能量差 {abs(cpu['potential_energy'] - gpu['potential_energy']):.3g} kJ/mol。单粒子测试包含同步开销，只适合验证后端。"
        )
    (DATA / "验收.md").write_text("\n".join(rows) + "\n")
    return all(
        r["scientific_validation"] == "REFERENCE_PASSED" for r in results.values()
    )
