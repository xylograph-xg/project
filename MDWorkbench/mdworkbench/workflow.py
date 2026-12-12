"""Local CPU execution; grompp resolves and validates interactions."""

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import numpy as np
from filelock import FileLock

from .common import ROOT, fresh, run, save, sha

WATER = ROOT / "methods/water"


def production_gate(bundle, approval):
    bundle = Path(bundle).resolve()
    if not approval:
        raise PermissionError("生产计算需要人工审核的完整体系与方案")
    record = json.loads(Path(approval).read_text())
    if (
        Path(approval).resolve().parent != ROOT / "training/approved"
        or record.get("decision") != "APPROVED_PRODUCTION"
        or not all(record.get(k) for k in ("reviewer", "scope", "evidence", "files"))
    ):
        raise PermissionError("生产审核不完整")
    ff = json.loads((bundle / "forcefield.json").read_text())
    protocol = json.loads((bundle / "protocol.json").read_text())
    for key, method in (("forcefield_review", ff), ("protocol_review", protocol)):
        review = record.get(key, {})
        if (
            review.get("decision") != "APPROVED"
            or not review.get("reviewer")
            or not review.get("evidence")
            or review.get("scope") != method["scope"]
        ):
            raise PermissionError("需要与适用范围匹配的力场和方法审核")
    if bundle_hashes(bundle) != record["files"]:
        raise PermissionError("输入版本与审核记录不符")


def bundle_hashes(folder):
    return {
        p.relative_to(folder).as_posix(): sha(p)
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def audit_processed(path, gro, ff):
    sections, molecules, counts, types, defaults = "", {}, [], set(), []
    for raw in path.read_text().splitlines():
        line = raw.partition(";")[0].strip()
        if line.startswith("["):
            sections = line.strip("[] ").lower()
        elif line and not line.startswith("#"):
            row = line.split()
            if sections == "atomtypes":
                types.add(row[0])
            elif sections == "defaults":
                defaults.append(row)
            elif sections == "moleculetype":
                name = row[0]
                molecules[name] = []
            elif sections == "atoms":
                molecules[name].append((row[1], row[4], float(row[6])))
            elif sections == "molecules":
                counts.append((row[0], int(row[1])))
    lines = gro.read_text().splitlines()
    expected = []
    charges = {}
    for name, n in counts:
        atoms = molecules[name]
        charge = sum(a[2] for a in atoms)
        if (
            any(a[0] not in types or a[0] not in ff["atom_types"] for a in atoms)
            or abs(charge - ff["molecular_charges"][name]) > 1e-4
        ):
            raise ValueError("原子类型或分子电荷不符")
        charges[name] = charge
        expected.extend([a[1] for a in atoms] * n)
    if (
        defaults != [ff["gromacs_defaults"]]
        or int(lines[1]) != len(expected)
        or [s[10:15].strip() for s in lines[2:-1]] != expected
    ):
        raise ValueError("混合规则、原子数或名称顺序不符")
    return {
        "counts": counts,
        "charges_e": charges,
        "defaults": defaults[0],
        "atoms": len(expected),
    }


def library_path():
    version = subprocess.check_output(
        ["gmx", "--version"], text=True, stderr=subprocess.STDOUT
    )
    return (
        Path(re.search(r"Data prefix:\s*(.+)", version)[1].strip())
        / "share/gromacs/top"
    )


def validate_bundle(folder, ff, protocol):
    required = (
        "name",
        "version",
        "source",
        "elements",
        "scope",
        "atom_types",
        "charge_model",
        "bond_angle_dihedral",
        "nonbonded",
        "mixing",
        "pairs14",
        "units",
        "parameterization",
        "validation",
        "limits",
        "molecular_charges",
        "gromacs_defaults",
    )
    if not all(ff.get(k) for k in required) or ff["units"] != "nm, ps, kJ/mol, e, u":
        raise ValueError("力场注册信息或单位不完整")
    visited = set()

    def includes(path):
        if path in visited:
            return
        visited.add(path)
        for line in path.read_text().splitlines():
            if re.match(r"\s*#\s*include\b", line):
                match = re.match(r'\s*#\s*include\s+["<]([^">]+)[">]', line)
                if not match:
                    raise ValueError("只支持明确的拓扑 include")
                ref = Path(match[1])
                choices = [(path.parent / ref).resolve(), (folder / ref).resolve()]
                dep = next(
                    (p for p in choices if p.is_relative_to(folder) and p.is_file()),
                    None,
                )
                if not dep or ref.is_absolute():
                    raise ValueError(f"拓扑依赖需要归档 {ref}")
                includes(dep)

    includes(folder / "system.top")
    stages = protocol["stages"]
    if not stages or len({s["name"] for s in stages}) != len(stages):
        raise ValueError("阶段为空或重名")
    for stage in stages:
        path = (folder / stage["mdp"]).resolve()
        if (
            not path.is_relative_to(folder)
            or not path.is_file()
            or re.search(
                r"^\s*include\s*=\s*[^;\s]",
                path.read_text(),
                re.MULTILINE | re.IGNORECASE,
            )
        ):
            raise ValueError("需要归档包内的 MDP 和本地拓扑依赖")


def import_bundle(source):
    from .training import params

    source = Path(source).resolve()
    out = fresh("audit")
    target = out / "input"
    if out.is_relative_to(source) or any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("需要自包含目录")
    shutil.copytree(source, target)
    ff = json.loads((target / "forcefield.json").read_text())
    protocol = json.loads((target / "protocol.json").read_text())
    validate_bundle(target, ff, protocol)
    mdp = protocol["stages"][0]["mdp"]
    run(
        [
            "gmx",
            "grompp",
            "-f",
            mdp,
            "-c",
            "start.gro",
            "-p",
            "system.top",
            "-o",
            "../audit.tpr",
            "-pp",
            "../processed.top",
            "-po",
            "../resolved.mdp",
        ],
        target,
        "../pre.log",
    )
    report = audit_processed(out / "processed.top", target / "start.gro", ff)
    save(
        out / "audit.json",
        {
            "status": "PREPROCESSED_ONLY",
            "report": report,
            "forcefield": ff,
            "input_hashes": bundle_hashes(target),
            "parameters": {
                s["name"]: params(target / s["mdp"]) for s in protocol["stages"]
            },
        },
    )
    return out


def prepare_water():
    out = fresh("spce")
    shutil.copytree(WATER, out / "input")
    version = run(["gmx", "--version"], out, "version.log")
    prefix = Path(re.search(r"Data prefix:\s*(.+)", version)[1].strip())
    lib = prefix / "share/gromacs/top"
    shutil.copyfile(lib / "spc216.gro", out / "input/start.gro")
    shutil.copytree(lib / "oplsaa.ff", out / "input/oplsaa.ff")
    return out


def execute(
    folder, production=True, approval=None, checkpoint_test=False, resume=False
):
    with FileLock(Path(folder) / ".workflow.lock", timeout=0):
        return _execute(folder, production, approval, checkpoint_test, resume)


def resume_run(folder, approval=None):
    folder = Path(folder).resolve()
    settings = json.loads((folder / "run-settings.json").read_text())
    return execute(folder, approval=approval, resume=True, **settings)


def _execute(folder, production, approval, checkpoint_test, resume):
    folder = Path(folder).resolve()
    inp = folder / "input"
    if production:
        production_gate(inp, approval)
    else:
        lib = library_path()
        reference = bundle_hashes(WATER)
        reference["start.gro"] = sha(lib / "spc216.gro")
        reference.update(
            {"oplsaa.ff/" + k: v for k, v in bundle_hashes(lib / "oplsaa.ff").items()}
        )
        if bundle_hashes(inp) != reference:
            raise PermissionError("教学模式只执行版本化 SPC/E 算例")
    ff = json.loads((inp / "forcefield.json").read_text())
    protocol = json.loads((inp / "protocol.json").read_text())
    validate_bundle(inp, ff, protocol)
    if ff["units"] != "nm, ps, kJ/mol, e, u":
        raise ValueError("力场单位未经支持")
    # Work in a private copy to retain relative includes and immutable receipts.
    work = folder / "execution"
    inputs = bundle_hashes(inp)
    if resume:
        recorded = json.loads((folder / "input-hashes.json").read_text())
        if inputs != recorded or any(
            sha(work / key) != value for key, value in inputs.items()
        ):
            raise ValueError("归档输入或执行副本已改变")
    else:
        shutil.copytree(inp, work)
        save(
            folder / "run-settings.json",
            {"production": production, "checkpoint_test": checkpoint_test},
        )
        save(folder / "input-hashes.json", inputs)
    previous = None
    structure = "start.gro"
    results = []
    for stage in protocol["stages"]:
        name, mdp, kind = (stage[k] for k in ("name", "mdp", "kind"))
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError("阶段名称无效")
        done = folder / (name + "-result.json")
        if resume and done.is_file():
            receipt = json.loads(done.read_text())
            if any(
                sha(work / key) != value for key, value in receipt["outputs"].items()
            ):
                raise ValueError("已完成阶段的输出发生变化")
            results.append(receipt["result"])
            structure, previous = name + ".gro", name
            continue
        args = [
            "gmx",
            "grompp",
            "-f",
            mdp,
            "-c",
            structure,
            "-p",
            "system.top",
            "-o",
            name + ".tpr",
            "-pp",
            name + ".top",
            "-po",
            name + "-resolved.mdp",
        ]
        if previous and (work / (previous + ".cpt")).exists():
            args += ["-t", previous + ".cpt"]
        prepared = folder / (name + "-prepared.json")
        continuing = resume and prepared.is_file()
        if continuing:
            recorded = json.loads(prepared.read_text())
            if not (work / (name + ".cpt")).is_file() or any(
                sha(work / k) != v for k, v in recorded.items()
            ):
                raise ValueError("缺少可续跑检查点或预处理文件已改变")
            pre = (work / (name + "-pre.log")).read_text()
        else:
            pre = run(args, work, name + "-pre.log")
        if re.search(r"^WARNING", pre, re.MULTILINE):
            raise ValueError("预处理警告")
        topology = audit_processed(work / (name + ".top"), work / structure, ff)
        md = [
            "gmx",
            "mdrun",
            "-deffnm",
            name,
            "-ntmpi",
            "1",
            "-ntomp",
            "1",
            "-nb",
            "cpu",
            "-pin",
            "off",
        ]
        split = checkpoint_test and kind == "sampling"
        if not continuing:
            save(
                prepared,
                {
                    name + suffix: sha(work / (name + suffix))
                    for suffix in (".tpr", ".top", "-resolved.mdp", "-pre.log")
                },
            )
        if split and not continuing:
            run(md + ["-nsteps", "100"], work, name + "-partial.log")
            partial = run(
                ["gmx", "dump", "-cp", name + ".cpt"], work, name + "-partial-cpt.log"
            )
            if not re.search(r"^step\s*=\s*100$", partial, re.MULTILINE):
                raise ValueError("分段检查点未落在第 100 步")
        if split or continuing:
            md += ["-cpi", name + ".cpt", "-append"]
        attempt = "-resume-" + uuid.uuid4().hex[:10] if continuing else "-run"
        run(md, work, name + attempt + ".log")
        log = (work / (name + ".log")).read_text()
        if (
            "Finished mdrun" not in log
            or re.search(
                r"LINCS WARNING|constraint error|non-finite|Fatal error",
                log,
                re.IGNORECASE,
            )
            or kind == "em"
            and "converged to Fmax" not in log
        ):
            raise ValueError(f"{name} 数值或结束状态异常")
        structure = name + ".gro"
        notes = re.findall(r"^NOTE [^\n]*\n((?:  [^\n]*\n)+)", pre, re.MULTILINE)
        result = {
            "stage": name,
            "topology": topology,
            "preprocessing_notes": [n.strip() for n in notes],
        }
        from .training import params

        result["parameters"] = params(work / mdp)
        for row in result["parameters"]:
            row.update(
                source=mdp, review="人工审核版本" if production else "本项目教学配置"
            )
        if kind != "em":
            import mdtraj as mt

            mdp_values = {}
            for line in (work / (name + "-resolved.mdp")).read_text().splitlines():
                key, sep, val = line.partition(";")[0].partition("=")
                if sep:
                    mdp_values[key.strip()] = val.strip()
            dt = float(mdp_values["dt"])
            end = (
                float(mdp_values["tinit"])
                + (int(mdp_values["init-step"]) + int(mdp_values["nsteps"])) * dt
            )
            run(["gmx", "check", "-f", name + ".xtc"], work, name + "-xtc.log")
            dump = run(["gmx", "dump", "-cp", name + ".cpt"], work, name + "-cpt.log")
            traj = mt.load_xtc(str(work / (name + ".xtc")), top=str(work / structure))
            if (
                not np.isclose(traj.time[-1], end)
                or not np.isfinite(traj.xyz).all()
                or not np.all(np.diff(traj.time) > 0)
            ):
                raise ValueError("轨迹不完整（要求输出最终步）")
            if int(re.search(r"^step\s*=\s*(\d+)", dump, re.MULTILINE)[1]) != int(
                mdp_values["init-step"]
            ) + int(mdp_values["nsteps"]):
                raise ValueError("检查点步数不符")
            run(
                [
                    "gmx",
                    "energy",
                    "-f",
                    name + ".edr",
                    "-o",
                    name + ".xvg",
                    "-xvg",
                    "none",
                ],
                work,
                name + "-energy.log",
                "Potential\nTemperature\n0\n",
            )
            energy = np.loadtxt(work / (name + ".xvg"), ndmin=2)
            import MDAnalysis as mda

            masses = mda.Universe(
                str(work / (name + ".tpr")), str(work / (name + ".gro"))
            ).atoms.masses
            every = int(mdp_values["nstxout-compressed"])
            if len(traj) < 2 or not np.allclose(
                np.diff(traj.time), every * dt, rtol=1e-4, atol=1e-6
            ):
                raise ValueError("轨迹帧缺失或保存间隔异常")
            if (
                np.any(masses < 0)
                or not np.isfinite(masses).all()
                or np.sum(masses) <= 0
            ):
                raise ValueError("拓扑质量无效")
            density = np.sum(masses) / 602.214076 / traj.unitcell_volumes
            if (
                energy.shape[1] != 3
                or not np.isfinite(energy).all()
                or not np.isclose(energy[-1, 0], end)
            ):
                raise ValueError("能量序列异常")
            for k, values in zip(
                ("potential_mean_kJ_mol", "temperature_mean_K", "density_mean_g_cm3"),
                (energy[:, 1], energy[:, 2], density),
            ):
                lo, hi = protocol[k]
                result[k] = float(np.mean(values))
                result[k.replace("_mean_", "_range_")] = [
                    float(np.min(values)),
                    float(np.max(values)),
                ]
                if not np.isfinite(values).all() or (
                    k.startswith(("temperature", "density")) and np.min(values) <= 0
                ):
                    raise ValueError(f"{k} 含非物理值")
                if not lo <= result[k] <= hi:
                    raise ValueError(f"{k} 超出方法范围")
            result.update(
                frames=len(traj),
                last_time_ps=float(traj.time[-1]),
                checkpoint_continuation=split,
            )
        suffixes = [".tpr", ".gro", ".log", ".edr", ".top", "-resolved.mdp"]
        if kind != "em":
            suffixes.extend([".cpt", ".xtc", ".xvg"])
        save(
            done,
            {
                "result": result,
                "outputs": {name + ext: sha(work / (name + ext)) for ext in suffixes},
            },
        )
        results.append(result)
        previous = name
    save(
        folder / "simulation.json",
        {
            "status": "REVIEWED_RUN" if production else "TEACHING_ONLY",
            "stages": results,
        },
    )
    return folder


def water():
    return execute(prepare_water(), production=False, checkpoint_test=True)
