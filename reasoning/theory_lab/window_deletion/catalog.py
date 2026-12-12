"""Write the run manifest and reconcile the reciprocal source-index links."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

from theory_lab.window_deletion.channel_audit import RUN, PREVIOUS, SOURCE

PARENT = RUN.parent
RESEARCH = PARENT.parent
PROJECT = SOURCE.parents[1]
SOURCE_INDICES = [
    PREVIOUS / "reverse-index.json", PARENT / "midnight-20261202/reverse-index.json",
    RESEARCH / "triplet-identifiability/reverse-index.json",
    RESEARCH / "triplet-exchange-response/reverse-index.json",
]
INPUTS = [
    PREVIOUS / n for n in ("oqao.json","kinluv.json","ptz.json","report.md","verification.json")
] + [RESEARCH/"triplet-identifiability/OQAO-SI.pdf",
     RESEARCH/"triplet-exchange-response/rates-input.json",
     RESEARCH/"triplet-exchange-response/kinluv-si.pdf"]
PRODUCERS = {
    "channel-audit.json":"channel_audit.py", "background.json":"background.py",
    "hu-prediction.json":"holdout_predictions.py", "hu-observations.json":"hu_observations.py",
    "hua-observations.json":"hua_trace.py", "zou-observation.json":"zou_trace.py",
    "occupation-bounds.json":"window_bounds.py","reversible-example.json":"reversible_example.py",
    "rate-intervals.json":"rate_intervals.py","uniformized.json":"uniformized.py",
    "preparation.json":"preparation.py","precision.json":"precision_check.py",
    "count-design.json":"count_design.py","calibration-budget.json":"calibration_budget.py",
    "subdivision.json":"subdivide.py","ta-shape.json":"ta_shape.py",
    "oqao-figure5.json":"main_figure.py","figure-consistency.json":"figure_consistency.py",
    "window-sensitivity.json":"window_sensitivity.py","late-channel.json":"late_channel.py",
    "tolerance-tree.json.gz":"tolerance.py","outward-rounding.json":"rounding_check.py",
    "tolerance.json":"tolerance.py","first-hit.json":"first_hit.py","ta-compatibility.json":"ta_compatibility.py",
    "window-evidence.png":"evidence_figure.py",
    "quench-certificate.json":"quench_certificate.py","verification.json":"verify.py","score.json":"score.py","selective-quench.json":"selective_quench.py",
}
AUTHORS = {
    "oqao-main.pdf":"Stuart et al. 2024, Chemical Science, archive PMC11318651, Fig.2 and Fig.5",
    "oqao-main-f5.jpg":"Stuart et al. 2024, archived Fig.5",
    "hu-fig2.xls":"Hu et al. 2022, Source Data Fig.2",
    "hu-figure-page.html":"Hu et al. 2022, Fig.2 caption",
    "hu-sup.pdf":"Hu et al. 2022, Supplementary Information",
    "hu-metadata.html":"Hu et al. 2022, article entry",
    "hua-preprint.pdf":"Hua et al. 2021, ChemRxiv v1 (Fig.4d)",
    "zou-supp.pdf":"Zou et al. 2021, ACS Figshare 13568608",
    "shizu2024-aws.xml":"Shizu et al. 2024, PMC11148104.1 Table 1",
    "shizu2024.html":"Shizu et al. 2024, Nature Communications",
    "shizu2024-sup.pdf":"Shizu et al. 2024, Supplementary Method 3",
    "shizu-rates.jpg":"Shizu et al. 2024, Fig.2",
}


def rel(path, base=RUN):
    return os.path.relpath(path,base)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,data):
    value=json.dumps(data,ensure_ascii=False,indent=2)+"\n"
    if path.exists() and path.read_text()==value:
        return
    with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False,encoding="utf-8") as tmp:
        tmp.write(value)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,path)


def main():
    entry=SOURCE/"README.md"
    inputs=[dict(path=rel(p),sha256=digest(p)) for p in INPUTS]
    scripts=sorted(SOURCE.glob("*.py"))+[SOURCE/"interval_steps.c"]
    scripts += [SOURCE.parent/"cross_material_kinetics"/n for n in ("window.py","paths.py","oqao.py")]
    source_code=[dict(path=rel(p),sha256=digest(p)) for p in scripts]
    items=[]
    for p in sorted(RUN.iterdir()):
        if p.name=="reverse-index.json" or not p.is_file() or p.name.startswith("."):
            continue
        name=p.name
        author=rel(SOURCE/PRODUCERS[name]) if name in PRODUCERS else AUTHORS.get(name,"本次研究或取源回执")
        if name.startswith("subdivision-") and name.endswith(".sqlite"):
            author=rel(SOURCE/"subdivide.py")
        items.append(dict(path=name,producer=author,consumer="report.md" if (RUN/"report.md").exists() else "findings.md",
                          sha256=digest(p)))
    manifest=dict(parent="../reverse-index.json",entry=rel(entry),models=rel(PROJECT/"models.json"),
                  status="status.md", report="report.md" if (RUN/"report.md").exists() else "findings.md",
                  source_indices=[rel(p) for p in SOURCE_INDICES],inputs=inputs,source_code=source_code,items=items)
    with (PARENT/".midnight-index.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        write(RUN/"reverse-index.json",manifest)
        parent_file=PARENT/"reverse-index.json"
        root=json.loads(parent_file.read_text())
        target=rel(RUN/"reverse-index.json",PARENT)
        rec=dict(path=target,producer=rel(entry,PARENT),consumer=rel(RUN/manifest["report"],PARENT))
        matches=[i for i,r in enumerate(root["items"]) if r["path"]==target]
        if matches: root["items"][matches[0]]=rec
        else: root["items"].append(rec)
        write(parent_file,root)
        for p in SOURCE_INDICES:
            d=json.loads(p.read_text())
            d["window_deletion_20261203"]=rel(RUN/"reverse-index.json",p.parent)
            write(p,d)

    stored=json.loads((RUN/"reverse-index.json").read_text())
    actual={p.name for p in RUN.iterdir() if p.is_file() and not p.name.startswith(".")
            and p.name!="reverse-index.json"}
    assert {r["path"] for r in stored["items"]}==actual
    for record in stored["items"]+stored["inputs"]+stored["source_code"]:
        path=Path(record["path"])
        assert not path.is_absolute() and digest(RUN/path)==record["sha256"],path
    for record in stored["items"]:
        if record["producer"].startswith(".."):
            assert (RUN/record["producer"]).is_file()
    print("Manifest verified:",len(actual),"artifacts,",len(inputs),"upstream records,",
          len(source_code),"source fingerprints")


if __name__=="__main__":
    main()
