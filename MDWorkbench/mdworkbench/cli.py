import argparse
import json
import os
import shutil
from pathlib import Path

from .analysis import analyze, read
from .common import ROOT, fresh, save
from .doctor import doctor
from .integrations import chem_reference, registry_geometry
from .oled import network
from .packing import composition, pack
from .quantum import extract
from .training import import_course
from .workflow import execute, import_bundle, production_gate, resume_run, water


def load(path):
    return json.loads(Path(path).read_text())


def demo():
    packed = pack(ROOT / "examples/packing/mixture.json")
    md = water()
    base = md / "execution/sample.tpr"
    f = read(base, base.with_suffix(".xtc"))
    save(md / "rdf.json", analyze(f, load(ROOT / "examples/water-rdf.json")))
    packet = extract(f, load(ROOT / "examples/water-export.json"))
    out = fresh("demo")
    save(
        out / "report.json",
        {
            "packing": os.path.relpath(packed, out),
            "water": os.path.relpath(md, out),
            "quantum": os.path.relpath(packet, out),
            "status": "TEACHING_ONLY",
        },
    )
    comp = load(packed / "report.json")
    stage = load(md / "simulation.json")["stages"][-1]
    samples = load(packet / "packet.json")["frames"]
    summary = [
        "# 本次 CPU 教学运行",
        "",
        f"装箱得到 {comp['atoms']} 个原子，各组分分子数为 {comp['composition']['counts']}。状态为 PACKED_GEOMETRY。",
        f"初始盒密度 {comp['initial_box_density_g_cm3']:.3f} g/cm³。",
        "",
        f"SPC/E 水采样 {stage['last_time_ps']:.2f} ps，共 {stage['frames']} 帧，平均温度 {stage['temperature_mean_K']:.2f} K。",
        f"短时 NVT 平均势能 {stage['potential_mean_kJ_mol']:.2f} kJ/mol（全体系），固定体积密度 {stage['density_mean_g_cm3']:.4f} g/cm³。",
        "",
        f"导出 {len(samples)} 个时间采样构象。有限轨迹尚不足以确定扩散系数或独立样本数。",
        "",
        f"[装箱记录](../{packed.name}/report.json) · [阶段记录](../{md.name}/simulation.json) · [氧氧 RDF](../{md.name}/rdf.json) · [构象包](../{packet.name}/packet.json)",
    ]
    (out / "report.md").write_text("\n".join(summary) + "\n")
    return out


def main():
    p = argparse.ArgumentParser(description="MDWorkbench 小体系建模与轨迹验证")
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("doctor", "water", "demo", "chem-reference"):
        sub.add_parser(cmd)
    for cmd in ("pack", "compose"):
        a = sub.add_parser(cmd)
        a.add_argument("config", type=Path)
        if cmd == "pack":
            a.add_argument("--count", type=int, default=1)
    for cmd in ("analyze", "extract", "network"):
        a = sub.add_parser(cmd)
        a.add_argument("spec")
        a.add_argument("topology")
        a.add_argument("trajectory", nargs="?")
        a.add_argument("--nonperiodic", action="store_true")
        for k in ("start", "stop", "stride"):
            a.add_argument("--" + k, type=int, default=1 if k == "stride" else None)
    a = sub.add_parser("import-course")
    a.add_argument("directory")
    a.add_argument("--source", required=True)
    a = sub.add_parser("registry-geometry")
    a.add_argument("name")
    a.add_argument("id", type=int)
    a = sub.add_parser("audit-bundle")
    a.add_argument("bundle", type=Path)
    a = sub.add_parser("resume")
    a.add_argument("directory")
    a.add_argument("--approval", type=Path)
    a = sub.add_parser("production")
    a.add_argument("bundle", type=Path)
    a.add_argument("--approval", type=Path)
    v = p.parse_args()
    if v.cmd in ("doctor", "water", "demo", "chem-reference"):
        result = {
            "doctor": doctor,
            "water": water,
            "demo": demo,
            "chem-reference": chem_reference,
        }[v.cmd]()
    elif v.cmd in ("pack", "compose"):
        c = load(v.config)
        if v.cmd == "pack":
            if v.count < 1:
                p.error("count 必须为正")
            result = [str(pack(v.config, c["seed"] + i)) for i in range(v.count)]
        else:
            result = composition(
                [g["weight"] for g in c["components"]],
                [g["mass_g_mol"] for g in c["components"]],
                c["total"],
                c["basis"],
                c["initial_density_g_cm3"],
            )
    elif v.cmd == "import-course":
        result = import_course(v.directory, v.source)
    elif v.cmd == "registry-geometry":
        result = registry_geometry(v.name, v.id)
    elif v.cmd == "audit-bundle":
        result = import_bundle(v.bundle)
    elif v.cmd == "resume":
        result = resume_run(v.directory, v.approval)
    elif v.cmd == "production":
        production_gate(v.bundle, v.approval)
        result = fresh("reviewed")
        shutil.copytree(v.bundle, result / "input")
        execute(result, True, v.approval)
    else:
        f = read(v.topology, v.trajectory, v.start, v.stop, v.stride, not v.nonperiodic)
        spec = load(v.spec)
        if v.cmd == "extract":
            result = extract(f, spec)
        else:
            result = fresh(v.cmd)
            save(
                result / "analysis.json",
                analyze(f, spec) if v.cmd == "analyze" else network(f, **spec),
            )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
