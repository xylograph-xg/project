import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .model import DATA, PREFIX, Job, sha, write_json


def command(*args, stdin=None):
    exe = PREFIX / "bin" / args[0]
    args = (str(exe), *args[1:])
    print("argv", args, flush=True)
    start = time.monotonic()
    proc = subprocess.run(args, input=stdin, text=True, check=False)
    with Path("commands.jsonl").open("a") as f:
        event = {
            "argv": args,
            "exit_code": proc.returncode,
            "wall_s": time.monotonic() - start,
        }
        f.write(json.dumps(event) + "\n")
    proc.check_returncode()


def run(job: Job):
    import numpy as np
    from ase.io import read

    e, t = job.engine, job.resources.threads
    if job.xyz:
        Path("input.xyz").write_text(job.xyz)
    if e == "rdkit":
        from rdkit import Chem
        from rdkit.Chem import AllChem

        mol = Chem.AddHs(Chem.MolFromSmiles(job.smiles))
        opts = AllChem.ETKDGv3()
        opts.randomSeed = 42
        if AllChem.EmbedMolecule(mol, opts) != 0:
            raise ValueError("ETKDG embedding failed")
        Chem.MolToMolFile(mol, "conformer.mol")
        return {"atoms": mol.GetNumAtoms(), "coordinate_unit": "angstrom"}
    if e == "pyscf":
        from pyscf import gto, lib, scf

        lib.num_threads(t)
        mol = gto.M(
            atom="input.xyz",
            basis="sto-3g",
            charge=job.charge,
            unit="Angstrom",
            max_memory=int(job.resources.memory_mb * 0.75),
        )
        calc = scf.RHF(mol)
        calc.chkfile = "scf.chk"
        if Path("restart.chk").exists():
            dm = calc.from_chk("restart.chk")
        else:
            dm = None
        energy = calc.kernel(dm0=dm)
        if not calc.converged:
            raise ValueError("SCF did not converge")
        return {"total_energy": energy, "unit": "hartree", "converged": True}
    if e in ("xtb", "crest"):
        args = ["--chrg", str(job.charge), "--uhf", str(job.multiplicity - 1)]
        if e == "crest":
            command("crest", "input.xyz", "--quick", "--gfn2", "-T", str(t), *args)
            frames = read("crest_conformers.xyz", ":", format="extxyz")
            if not frames:
                raise ValueError("empty ensemble")
            return {"conformers": len(frames)}
        if Path("restart.xtb").is_file():
            shutil.copyfile("restart.xtb", "xtbrestart")
        command(
            "xtb",
            "input.xyz",
            "--gfn",
            "2",
            "--opt" if job.task_type == "optimize" else "--sp",
            *args,
        )
        log = Path("stdout.log").read_text(errors="replace")
        if job.task_type == "optimize":
            if "GEOMETRY OPTIMIZATION CONVERGED" not in log:
                raise ValueError("optimization did not converge")
            read("xtbopt.xyz")
        return {
            "total_energy": float(re.findall(r"TOTAL ENERGY\s+(-?[\d.]+)", log)[-1]),
            "unit": "Eh",
        }
    if e == "packmol":
        deck = """tolerance 2.0
filetype xyz
output packed.xyz
seed 42
structure input.xyz
  number 4
  inside box 0. 0. 0. 15. 15. 15.
end structure
"""
        Path("pack.inp").write_text(deck)
        command("packmol", stdin=deck)
        atoms = read("packed.xyz", format="xyz")
        n = len(read("input.xyz", format="xyz"))
        if len(atoms) != 4 * n:
            raise ValueError("incomplete box")
        from scipy.spatial import cKDTree

        blocks = atoms.positions.reshape(4, n, 3)
        nearest = min(
            cKDTree(blocks[i]).query(blocks[j])[0].min()
            for i in range(4)
            for j in range(i)
        )
        return {
            "atoms": len(atoms),
            "minimum_inter_molecular_distance": float(nearest),
            "unit": "angstrom",
        }
    if e == "openbabel":
        command("obabel", "-ixyz", "input.xyz", "-osdf", "-O", "converted.sdf")
        from rdkit import Chem

        if Chem.MolFromMolFile("converted.sdf", removeHs=False) is None:
            raise ValueError("unreadable converted SDF")
        return {"format": "sdf"}
    if job.task_type == "argon_regression":
        import tarfile

        archive = DATA / "regressiontests-2026.3.tar.gz"
        if (
            sha(archive)
            != "ec28a220729e8ad5e2a668919d201b3f283d37ecd3d6e7aa0f7c8a2fa278fa6a"
        ):
            raise ValueError("GROMACS 官方回归数据校验失败")
        with tarfile.open(archive) as tar:
            for name in ("conf.gro", "topol.top", "grompp.mdp", "reference_s.edr"):
                source = tar.extractfile("regressiontests-2026.3/complex/argon/" + name)
                Path(name).write_bytes(source.read())
        args = (
            "gmx",
            "mdrun",
            "-s",
            "argon.tpr",
            "-deffnm",
            "argon",
            "-ntmpi",
            "1",
            "-ntomp",
            str(t),
            "-pin",
            "off",
        )
        files = ("argon.tpr", "argon.cpt", "argon.edr", "argon.log", "argon.trr")
        if Path("restart").is_dir():
            for name in files:
                shutil.copyfile(Path("restart") / name, name)
        else:
            command(
                "gmx",
                "grompp",
                "-f",
                "grompp.mdp",
                "-p",
                "topol.top",
                "-c",
                "conf.gro",
                "-o",
                "argon.tpr",
            )
            command(*args, "-nsteps", "10")
        partial = Path("checkpoint.partial")
        partial.mkdir()
        for name in files:
            shutil.copyfile(name, partial / name)
        partial.rename("checkpoint")
        command(*args, "-cpi", "argon.cpt", "-append")
        for prefix in ("argon", "reference_s"):
            command(
                "gmx",
                "energy",
                "-f",
                prefix + ".edr",
                "-o",
                prefix + ".xvg",
                "-xvg",
                "none",
                stdin="Potential\n0\n",
            )
        values = np.loadtxt("argon.xvg")
        ref = np.loadtxt("reference_s.xvg")
        if not np.array_equal(values[:, 0], ref[:, 0]):
            raise ValueError("实际与官方参考时间点不一致")
        return {
            "potential_energy": values[-1, 1],
            "unit": "kJ/mol",
            "frames": len(ref),
            "max_absolute_difference": float(np.max(np.abs(ref[:, 1] - values[:, 1]))),
        }
    if e == "gromacs":
        top = PREFIX / "share/gromacs/top"
        shutil.copyfile(top / "spc216.gro", "water.gro")
        Path("water.top").write_text(
            '#include "oplsaa.ff/forcefield.itp"\n#include "oplsaa.ff/spc.itp"\n[ system ]\nWater\n[ molecules ]\nSOL 216\n'
        )
        Path("em.mdp").write_text(
            "integrator=steep\nnsteps=500\nemtol=1000\nrcoulomb=0.8\nrvdw=0.8\nrlist=0.8\n"
        )
        command(
            "gmx",
            "grompp",
            "-f",
            "em.mdp",
            "-c",
            "water.gro",
            "-p",
            "water.top",
            "-o",
            "water.tpr",
        )
        command(
            "gmx",
            "mdrun",
            "-deffnm",
            "em",
            "-s",
            "water.tpr",
            "-ntmpi",
            "1",
            "-ntomp",
            str(t),
            "-pin",
            "off",
        )
        log = Path("em.log").read_text()
        if "converged to Fmax" not in log or not Path("em.gro").exists():
            raise ValueError("minimization did not converge")
        return {
            "potential_energy": float(
                re.findall(r"Potential Energy\s*=\s*(\S+)", log)[-1]
            ),
            "unit": "kJ/mol",
            "atoms": int(Path("em.gro").read_text().splitlines()[1]),
        }
    if e == "openmm":
        import openmm as mm
        from openmm import unit

        system = mm.System()
        force = mm.CustomExternalForce("0.5*k*x^2")
        force.addGlobalParameter("k", 100.0)
        system.addParticle(1.0)
        force.addParticle(0, [])
        system.addForce(force)
        name = job.parameters.get("platform", "CPU")
        context = mm.Context(
            system, mm.VerletIntegrator(0.001), mm.Platform.getPlatformByName(name)
        )
        context.setPositions([[0.2, 0, 0]])
        platform = context.getPlatform()
        props = {
            p: platform.getPropertyValue(context, p)
            for p in platform.getPropertyNames()
        }

        def measure():
            return (
                context.getState(getEnergy=True)
                .getPotentialEnergy()
                .value_in_unit(unit.kilojoules_per_mole)
            )

        energy = measure()
        start = time.perf_counter()
        for _ in range(100):
            measure()
        return {
            "potential_energy": energy,
            "unit": "kJ/mol",
            "platform": platform.getName(),
            "properties": props,
            "seconds_100_queries": time.perf_counter() - start,
        }
    raise ValueError("engine unavailable")


def entry():
    if sys.stdin.readline().strip() != "go":
        return
    import signal
    import threading

    owner = int(os.environ["CHEM_OWNER_PID"])

    def watch_owner():
        while os.getppid() == owner:
            time.sleep(0.25)
        os.killpg(os.getpgrp(), signal.SIGKILL)

    threading.Thread(target=watch_owner, daemon=True).start()
    try:
        result = run(Job.model_validate_json(Path("input.json").read_text()))
        write_json(Path("values.json"), result)
    except (ValueError, IndexError, OSError, subprocess.CalledProcessError) as exc:
        kind = (
            "ENGINE_EXIT"
            if isinstance(exc, subprocess.CalledProcessError)
            else "INVALID_OUTPUT"
        )
        if isinstance(exc, FileNotFoundError):
            kind = "MISSING_FILE"
        write_json(Path("failure.json"), {"kind": kind, "message": str(exc)})
        raise
