import re
import shlex
import shutil
from pathlib import Path

from .common import fresh, save, sha

MEANING = dict(
    integrator="时间推进或能量最小化算法",
    nsteps="最大积分或最小化步数",
    emtol="最大原子受力收敛阈值 kJ mol⁻¹ nm⁻¹",
    emstep="最小化初始步长 nm",
    dt="积分步长 ps",
    rcoulomb="实空间静电截断 nm",
    rvdw="范德华截断 nm",
    coulombtype="静电长程求和方法",
    pbc="周期边界维度",
    tcoupl="温度耦合算法",
    pcoupl="压力耦合算法",
    continuation="使用已满足约束的输入状态",
    nstenergy="能量存储步间隔",
    nstlog="日志步间隔",
    **{
        "cutoff-scheme": "邻居表截断方案",
        "tc-grps": "温控组",
        "tau-t": "温控时间常数 ps",
        "ref-t": "目标温度 K",
        "gen-vel": "是否初始化速度",
        "gen-temp": "初始速度分布温度 K",
        "gen-seed": "速度种子",
        "ld-seed": "随机温控噪声种子",
        "nstxout-compressed": "压缩轨迹写出步间隔",
    },
)


def params(path):
    entries = []
    for line in path.read_text().splitlines():
        key, sep, v = line.partition(";")[0].partition("=")
        if sep:
            k = key.strip().lower().replace("_", "-")
            entries.append(
                {
                    "key": k,
                    "value": v.strip(),
                    "meaning": MEANING.get(k, "待查相应版本 GROMACS 手册"),
                    "review": "待人工审核",
                }
            )
    return entries


def import_course(source, citation):
    source = Path(source).resolve()
    if not source.is_dir() or not citation.strip():
        raise ValueError("需要课程目录与来源")
    out = fresh("course")
    if out.is_relative_to(source) or any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("需要独立且无符号链接的资料目录")
    dst = out / "originals"
    shutil.copytree(source, dst)
    files = sorted(p for p in dst.rglob("*") if p.is_file())
    if not files:
        raise ValueError("没有输入文件")
    report, checks = [], []
    for p in files:
        rel = p.relative_to(dst).as_posix()
        digest = sha(p)
        checks.append(f"{digest}  {rel}")
        item = {"file": rel, "sha256": digest}
        if p.suffix in (".top", ".itp"):
            item["includes"] = []
            for ref in re.findall(
                r'^\s*#include\s+["<]([^">]+)', p.read_text(), re.MULTILINE
            ):
                dep = (p.parent / ref).resolve()
                item["includes"].append(
                    {
                        "reference": ref,
                        "local": dep.is_relative_to(dst) and dep.is_file(),
                    }
                )
        if p.suffix == ".mdp":
            item["parameters"] = params(p)
        if p.suffix.lower() == ".tcl":
            refs = re.findall(
                r'^\s*(?:source|mol\s+(?:new|addfile))\s+["{]?([^"};\s]+)',
                p.read_text(errors="replace"),
                re.MULTILINE,
            )
            item["static_references"] = [
                {
                    "reference": r,
                    "found": (p.parent / r).resolve().is_relative_to(dst)
                    and (p.parent / r).is_file(),
                }
                for r in refs
            ]
        if p.suffix.lower() in (".xtc", ".trr", ".edr", ".cpt"):
            item["same_stem_candidates"] = [
                q.relative_to(dst).as_posix()
                for q in files
                if q.parent == p.parent and q.stem == p.stem and q != p
            ]
        report.append(item)
    (out / "SHA256SUMS").write_text("\n".join(checks) + "\n")
    tops = list(dst.rglob("*.top"))
    gros = list(dst.rglob("*.gro"))
    commands = []
    if len(tops) == len(gros) == 1:
        args = lambda p: shlex.quote(str(Path("originals") / p.relative_to(dst)))
        for i, p in enumerate(dst.rglob("*.mdp")):
            commands.append(
                f"gmx grompp -f {args(p)} -p {args(tops[0])} -c {args(gros[0])} -o preview-{i}.tpr"
            )
    save(
        out / "course.json",
        {
            "source": citation,
            "status": "UNREVIEWED_COURSE",
            "files": report,
            "integrity_test": "cd originals && shasum -a 256 -c ../SHA256SUMS",
            "preprocessing_candidates": commands,
            "applicability": "候选预处理命令需核对阶段、初态和检查点。OLED 迁移需审核适用化学空间、相态及目标性质。",
        },
    )
    return out
