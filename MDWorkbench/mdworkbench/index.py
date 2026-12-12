"""Relative links between the source checkout and its external run data."""

import os

from filelock import FileLock

from .common import DATA, ROOT, save

KINDS = {
    "pack": ("packing.py", "几何检查与后续人工审核"),
    "spce": ("workflow.py", "阶段验收、轨迹分析及抽取"),
    "reviewed": ("workflow.py", "经审核的研究任务"),
    "audit": ("workflow.py", "力场与方法核验"),
    "quantum": ("quantum.py", "QuantumLab 几何读取"),
    "registry": ("integrations.py", "MolRegistry 身份与结构装箱"),
    "chem": ("integrations.py", "ChemRuntime 调度参考"),
    "oled": ("packing.py", "分层装箱演示"),
    "reader": ("analysis.py", "外部轨迹的本地索引缓存"),
    "analyze": ("analysis.py", "轨迹分析结果"),
    "network": ("oled.py", "分子几何邻接图"),
    "demo": ("cli.py", "综合演示报告"),
    "course": ("training.py", "课程复现与来源审核"),
}


def refresh():
    DATA.mkdir(exist_ok=True, parents=True)
    with FileLock(DATA / ".index.lock"):
        rows = []
        for path in sorted(DATA.iterdir()):
            if path.name.startswith(".") or path.name == "reverse-index.json":
                continue
            kind = path.name.partition("-")[0]
            if kind in KINDS:
                module, consumer = KINDS[kind]
                source = ROOT / "mdworkbench" / module
            else:
                source = ROOT / "Makefile"
                consumer = (
                    "安装、环境或验收记录"
                    if path.name
                    in {
                        "tests",
                        "matplotlib",
                        "bootstrap.log",
                        "install.log",
                        "tests.log",
                        "ready.log",
                        "doctor.json",
                    }
                    else "归属待核对"
                )
            rows.append(
                {
                    "path": path.name,
                    "producer": os.path.relpath(source, DATA),
                    "consumer": consumer,
                }
            )
        save(
            DATA / "reverse-index.json",
            {"project": os.path.relpath(ROOT / "README.md", DATA), "items": rows},
        )
