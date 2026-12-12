import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import psutil

from .model import DATA, PREFIX, write_json
from .store import environment, now


def probe(*argv, timeout=30):
    try:
        p = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        return {"code": p.returncode, "text": (p.stdout + p.stderr).strip()[:12000]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"code": None, "text": str(exc)}


def doctor():
    versions, env_id, _ = environment()
    checks = {}
    for package, module in {
        "pyscf": "pyscf",
        "ase": "ase",
        "rdkit": "rdkit",
        "numpy": "numpy",
        "scipy": "scipy",
        "pandas": "pandas",
        "matplotlib-base": "matplotlib",
        "h5py": "h5py",
        "pint": "pint",
        "pydantic": "pydantic",
        "pytest": "pytest",
        "mdanalysis": "MDAnalysis",
        "mdtraj": "mdtraj",
        "openmm": "openmm",
        "cclib": "cclib",
        "psutil": "psutil",
    }.items():
        try:
            mod = importlib.import_module(module)
            checks[module] = {
                "status": "AVAILABLE",
                "path": mod.__file__,
                "version": versions[package],
            }
        except Exception as exc:
            checks[module] = {"status": "UNAVAILABLE", "error": str(exc)}
    for name, package, flag in [
        ("xtb", "xtb", "--version"),
        ("crest", "crest", "--version"),
        ("gmx", "gromacs", "--version"),
        ("packmol", "packmol", "--version"),
        ("obabel", "openbabel", "-V"),
    ]:
        exe = PREFIX / "bin" / name
        res = probe(str(exe), flag)
        checks[name] = {
            "path": str(exe),
            "version": versions.get(package),
            "architecture": probe("file", "-Lb", exe)["text"],
            "probe": res,
            "status": "AVAILABLE" if res["code"] == 0 else "UNAVAILABLE",
        }
    tools = {}
    for exe, flag in [
        ("brew", "--version"),
        ("clang", "--version"),
        ("gfortran", "--version"),
        ("cmake", "--version"),
        ("conda", "--version"),
        ("micromamba", "--version"),
        ("python3", "-V"),
    ]:
        paths = [shutil.which(exe)]
        if exe == "micromamba":
            paths.insert(0, str(PREFIX.parent / "tools/micromamba"))
        paths = [Path(p) for p in paths if p and Path(p).is_file()]
        tools[exe] = (
            {"path": str(paths[0]), "probe": probe(paths[0], flag)}
            if paths
            else {"status": "UNAVAILABLE"}
        )
    optional = {}
    for name, candidates in {
        "ORCA": ["orca"],
        "Gaussian": ["g16", "g09"],
        "Multiwfn": ["Multiwfn"],
        "VMD": ["vmd", "VMD.app"],
        "Avogadro": ["avogadro2", "Avogadro2.app", "Avogadro.app"],
    }.items():
        found = [
            str(path)
            for c in candidates
            for path in [
                Path("/Applications") / c,
                Path(shutil.which(c) or "/nonexistent"),
            ]
            + list((Path.home() / "venv").glob("*/bin/" + c))
            if path.exists()
        ]
        optional[name] = {
            "candidates": found,
            "status": "BLOCKED"
            if name in ("ORCA", "Gaussian") or found
            else "UNAVAILABLE",
        }
    homes = sorted(
        set(p.parent.parent for p in (Path.home() / "venv").glob("*/bin/python"))
        | {Path.home() / "venv", PREFIX}
    )
    envs = []
    metadata = "import importlib.metadata as m,json,platform,sys; wanted=set('rdkit pyscf numpy scipy torch MDAnalysis mdtraj'.lower().split());print(json.dumps([platform.machine(),sys.version.split()[0],{d.metadata['Name']:d.version for d in m.distributions() if (d.metadata['Name'] or '').lower() in wanted}]))"
    for prefix in homes:
        exe = prefix / "bin/python"
        if exe.is_file():
            envs.append(
                {"path": str(prefix), "packages": probe(exe, "-I", "-c", metadata)}
            )
    external = {}
    for exe, flag in [
        ("obabel", "-V"),
        ("gmx", "--version"),
        ("packmol", "--version"),
        ("xtb", "--version"),
        ("crest", "--version"),
    ]:
        paths = {Path(d) / exe for d in os.get_exec_path() if Path(d) != PREFIX / "bin"}
        external[exe] = [
            {
                "path": str(p),
                "architecture": probe("file", "-Lb", p)["text"],
                "version_probe": probe(p, flag),
            }
            for p in sorted(paths)
            if p.is_file() and os.access(p, os.X_OK)
        ]
    optional["PyTorch MPS"] = {
        "status": "UNAVAILABLE",
        "reason": "当前隔离环境未安装 PyTorch；此轮 GPU 参考计算使用 OpenMM OpenCL",
    }
    native_libs = {
        p: probe("file", "-Lb", PREFIX / "lib" / p)["text"]
        for p in (
            "libomp.dylib",
            "libblas.dylib",
            "liblapack.dylib",
            "libgfortran.5.dylib",
        )
    }
    gpu = probe("system_profiler", "SPDisplaysDataType")
    mem = probe("memory_pressure", "-Q")
    deps = probe(sys.executable, "-Im", "pip", "check")
    import plistlib

    platforms = (
        [
            sys.modules["openmm"].Platform.getPlatform(i).getName()
            for i in range(sys.modules["openmm"].Platform.getNumPlatforms())
        ]
        if checks["openmm"]["status"] == "AVAILABLE"
        else []
    )
    desktops = {}
    for app in Path("/Applications").glob("Chem*.app"):
        info = app / "Contents/Info.plist"
        if info.exists():
            with info.open("rb") as stream:
                meta = plistlib.load(stream)
            binary = app / "Contents/MacOS" / meta.get("CFBundleExecutable", "")
            desktops[app.stem] = {
                "path": str(app),
                "version": meta.get("CFBundleShortVersionString"),
                "architecture": probe("file", "-Lb", binary)["text"],
                "status": "DISCOVERED",
            }
    audit = dict(
        desktop_chemistry=desktops,
        time=now(),
        macOS=platform.mac_ver()[0],
        architecture=platform.machine(),
        cpu=probe("sysctl", "-n", "machdep.cpu.brand_string")["text"],
        logical_cores=psutil.cpu_count(),
        physical_cores=psutil.cpu_count(logical=False),
        ram_bytes=psutil.virtual_memory().total,
        memory_available_bytes=psutil.virtual_memory().available,
        memory_pressure=mem,
        gpu=gpu,
        openmm_platforms=platforms,
        disk_free_bytes=shutil.disk_usage(DATA).free,
        xcode_clt=probe("xcode-select", "-p"),
        rosetta=probe("arch", "-x86_64", "/usr/bin/uname", "-m"),
        translated=probe("sysctl", "-in", "sysctl.proc_translated"),
        environment_id=env_id,
        prefix=str(PREFIX),
        programs=checks,
        tools=tools,
        optional=optional,
        libraries=native_libs,
        python_environments=envs,
        dependency_check=deps,
        external_engines=external,
        package_platforms=sorted(
            {
                json.loads(p.read_text()).get("subdir", "?")
                for p in (PREFIX / "conda-meta").glob("*.json")
            }
        ),
        conda_prefix_candidates=[
            str(p)
            for root in (Path.home(), Path("/opt"), Path("/opt/homebrew"))
            for pat in ("miniforge*", "miniconda*", "anaconda*", "mambaforge*")
            for p in root.glob(pat)
        ],
    )
    write_json(DATA / "machine_inventory.json", audit)
    lines = [
        "# ChemRuntime 本机环境审计",
        "",
        f"采集时间 {audit['time']}。macOS {audit['macOS']}，{audit['cpu']}，{audit['architecture']}，{audit['logical_cores']} 个逻辑核心。",
        f"总内存 {audit['ram_bytes'] / 2**30:.0f} GiB，可用 {audit['memory_available_bytes'] / 2**30:.1f} GiB，数据卷剩余 {audit['disk_free_bytes'] / 2**30:.1f} GiB。",
        mem["text"],
        "",
        gpu["text"],
        "",
        f"OpenMM 枚举平台 {', '.join(platforms)}。GROMACS 后端见下方版本探针。",
        "",
        f"Rosetta x86_64 执行探针 {audit['rosetta']}。项目 Conda 包平台 {audit['package_platforms']}。",
        "",
        f"隔离环境依赖检查 {deps['text']}。已有 Python 环境采样 {len(envs)} 个，版本差异见 JSON。运行入口使用 -I 和独立 PATH。",
        "",
        "|软件|版本|状态|",
        "|---|---|---|",
    ]
    lines += [
        f"|{n}|{v.get('version', '—')}|{v['status']}|"
        for n, v in (checks | optional).items()
    ]
    lines += ["", "## 工具链与环境差异", ""]
    for name, value in tools.items():
        lines.append(f"- {name}　{value.get('path', 'UNAVAILABLE')}")
    lines += [
        "",
        "独立前缀采用 OpenBLAS、LLVM OpenMP、LAPACK 与 GNU Fortran 运行库。下表仅统计可读 Python 环境的已安装元数据。",
        "",
        "|环境|架构|Python|核心库版本|",
        "|---|---|---|---|",
    ]
    for e in envs:
        if e["packages"]["code"] == 0:
            arch, py, packages = json.loads(e["packages"]["text"])
            lines.append(f"|{Path(e['path']).name}|{arch}|{py}|{packages}|")
    lines += [
        "",
        "工具链、候选程序实际路径、BLAS/LAPACK/Fortran/OpenMP 二进制架构和版本探针见 [机器清单](machine_inventory.json)。",
    ]
    (DATA / "环境审计.md").write_text("\n".join(lines) + "\n")
    print(DATA / "环境审计.md")
    return deps["code"] == 0 and all(
        v["status"] == "AVAILABLE" for v in checks.values()
    )
