import difflib
import hashlib
import json
import math
import os
import sqlite3
import tempfile
from pathlib import Path

import pymupdf
from jsonschema import Draft202012Validator

from .spec import SPECS


def encode(item):
    return json.dumps(item, ensure_ascii=False, sort_keys=True, allow_nan=False)


def validate(kind, item):
    encode(item)
    Draft202012Validator(SPECS[kind]).validate(item)


def norm(text):
    return " ".join(text.split())


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Library:
    def __init__(self, root=None):
        self.root = Path(
            root
            or os.environ.get("CHEMEVIDENCE_DATA", Path.home() / "process/ChemEvidence")
        )
        self.assets = self.root / "assets"
        self.assets.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(
            self.root / "methods.sqlite3", timeout=30, isolation_level="IMMEDIATE"
        )
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS platform_records(id TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cards(id TEXT, rev INTEGER, body TEXT NOT NULL, PRIMARY KEY(id,rev));
        CREATE TABLE IF NOT EXISTS reviews(id TEXT, rev INTEGER, seq INTEGER PRIMARY KEY, decision TEXT, reviewer TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS benchmarks(id TEXT PRIMARY KEY, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runs(benchmark TEXT, seq INTEGER PRIMARY KEY, body TEXT NOT NULL);
        """)

    def asset(self, path):
        data = Path(path).read_bytes()
        key = digest(data)
        with tempfile.NamedTemporaryFile(dir=self.assets, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(data)
                f.flush()
                os.replace(tmp, self.assets / key)
            finally:
                tmp.unlink(missing_ok=True)
        return key

    def bytes(self, key):
        data = (self.assets / key).read_bytes()
        if digest(data) != key:
            raise ValueError("材料哈希不符")
        return data

    def source(self, meta, path):
        validate("source", meta)
        data = Path(path).read_bytes()
        if digest(data) != meta["pdf_hash"]:
            raise ValueError("来源 PDF 哈希不符")
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or not len(doc):
                raise ValueError("需要可读 PDF")
        if self.asset(path) != meta["pdf_hash"]:
            raise ValueError("导入过程中来源变更")
        self.fixed("sources", meta["source_id"], meta)

    def fixed(self, table, key, item):
        with self.db:
            self.db.execute(
                f"INSERT OR IGNORE INTO {table} VALUES(?,?)", (key, encode(item))
            )
            if self.get(table, key) != item:
                raise ValueError("同一编号已登记不同内容")

    def get(self, table, key):
        row = self.db.execute(f"SELECT body FROM {table} WHERE id=?", (key,)).fetchone()
        if not row:
            raise ValueError(f"未登记 {table} {key}")
        return json.loads(row[0])

    def check(self, c):
        validate("card", c)
        if c["provenance"] == "cited" and not c["method_sources"]:
            raise ValueError("需登记引用来源")
        rows = self.db.execute(
            "SELECT body FROM sources WHERE json_extract(body,'$.pdf_hash')=?",
            (c["source_file_hash"],),
        )
        availability = c["source_availability"]
        if availability["main"] == "available":
            if not any(
                s["paper_id"] == c["paper_id"]
                and s["doi"] == c["doi"]
                and s["source_type"] == "main"
                for s in (json.loads(r[0]) for r in rows)
            ):
                raise ValueError("缺少匹配的正文来源")
            self.bytes(c["source_file_hash"])
        elif c["source_file_hash"] or not availability["note"]:
            raise ValueError("正文缺失时须记录原因并清空正文指纹")
        if availability["si"] == "available":
            known = self.db.execute(
                "SELECT body FROM sources WHERE json_extract(body,'$.paper_id')=? AND json_extract(body,'$.source_type')='si'",
                (c["paper_id"],),
            )
            if not any(json.loads(r[0])["doi"] == c["doi"] for r in known):
                raise ValueError("宣称可用的 SI 尚未登记")
        ids = set()
        for e in c["evidence"]:
            s = self.get("sources", e["source_id"])
            if availability[e["source_type"]] != "available":
                raise ValueError("材料状态与证据冲突")
            if (
                s["paper_id"] != c["paper_id"]
                or s["doi"] != c["doi"]
                or e["doi"] != s["doi"]
                or e["source_type"] != s["source_type"]
                or s["pdf_hash"] != e["pdf_hash"]
            ):
                raise ValueError("证据与来源身份不符")
            if e["evidence_item_id"] in ids or e["evidence_id"] != f"P{e['page']:03d}":
                raise ValueError("证据编号错误")
            ids.add(e["evidence_item_id"])
            with pymupdf.open(stream=self.bytes(s["pdf_hash"]), filetype="pdf") as doc:
                if (
                    e["page"] > len(doc)
                    or len(norm(e["quote"])) < 15
                    or norm(e["quote"]) not in norm(doc[e["page"] - 1].get_text())
                ):
                    raise ValueError(f"逐页引文校验失败 {e['evidence_item_id']}")
        refs = list(c["validation_evidence"])
        for field, items in c["field_evidence"].items():
            if field not in c:
                raise ValueError("未知证据字段 " + field)
            refs.extend(items)
        for entry in [*c["parameters"].values(), *c["calculated_properties"]]:
            refs.extend(entry["evidence_refs"])
        if set(refs) - ids:
            raise ValueError("悬空证据引用")
        if (
            c["provenance"] == "performed"
            and c["software"]
            and c["evidence"]
            and not c["field_evidence"].get("software")
        ):
            raise ValueError("已报告的软件需要字段证据")
        for k in ["structure_hash", "raw_data_hash"]:
            if c[k]:
                self.bytes(c[k])

    def latest(self, key, rev=None):
        row = self.db.execute(
            "SELECT rev,body FROM cards WHERE id=? AND (? IS NULL OR rev=?) ORDER BY rev DESC LIMIT 1",
            (key, rev, rev),
        ).fetchone()
        if not row:
            raise ValueError("方法版本不存在")
        return row[0], json.loads(row[1])

    def save(self, c, base=0):
        self.check(c)
        if c["review_status"] != "pending" or c["reproducibility_status"] not in (
            "EXTRACTED",
            "INCOMPLETE",
        ):
            raise ValueError("导入不能授予审核或验证状态")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            key = c["method_id"]
            row = self.db.execute(
                "SELECT rev,body FROM cards WHERE id=? ORDER BY rev DESC LIMIT 1",
                (key,),
            ).fetchone()
            if row and json.loads(row[1]) == c:
                return row[0]
            rev = row[0] if row else 0
            if rev != base:
                raise ValueError("基准版本已变化")
            if row and json.loads(row[1])["paper_id"] != c["paper_id"]:
                raise ValueError("论文身份不可变")
            if c["doi"]:
                conflict = self.db.execute(
                    "SELECT 1 FROM cards WHERE lower(json_extract(body,'$.doi'))=lower(?) AND json_extract(body,'$.paper_id')<>?",
                    (c["doi"], c["paper_id"]),
                ).fetchone()
                if conflict:
                    raise ValueError("同一 DOI 已归入其他 paper_id")
            self.db.execute(
                "INSERT INTO cards VALUES(?,?,?)", (key, rev + 1, encode(c))
            )
            return rev + 1

    def assessment(self, c, rev):
        self.check(c)
        key = c["method_id"]
        missing = [k for k, v in c["parameters"].items() if v["status"] == "missing"]
        checks = {
            "方法描述": bool(
                c["theoretical_method"] and c["workflow_steps"] and c["evidence"]
            ),
            "输入结构": bool(c["structure_hash"]),
            "参数完整": not missing,
            "软件版本": bool(c["software"] and c["software_version"]),
            "原始数据": bool(c["raw_data_hash"]),
            "验证依据": bool(c["validation_evidence"]),
            "适用范围": bool(c["applicability"] and c["target_system"]),
            "执行条件": bool(
                c["input_requirements"]
                and c["resources"]
                and c["provenance"] == "performed"
            ),
        }
        for k in (
            "software",
            "software_version",
            "theoretical_method",
            "workflow_steps",
            "target_system",
        ):
            if c[k] and not c["field_evidence"].get(k):
                checks["方法描述"] = False
        checks["材料可用"] = c["source_availability"]["main"] == "available" and c[
            "source_availability"
        ]["si"] in ("available", "not_applicable")
        if c["method_category"].startswith("md_"):
            essential = ("force_field", "components", "ensemble", "timestep")
        elif c["method_category"] == "excited_state":
            essential = (
                "excited_state_method",
                "excitation_definition",
                "geometry_method",
            )
        else:
            essential = ("geometry_method",)
        checks["核心参数有原文"] = all(
            c["parameters"][k]["status"] == "reported" for k in essential
        )
        possible = all(checks.values())
        review = self.db.execute(
            "SELECT decision FROM reviews WHERE id=? AND rev=? ORDER BY seq DESC LIMIT 1",
            (key, rev),
        ).fetchone()
        decision = review[0] if review else "pending"
        cases = [
            r[0]
            for r in self.db.execute(
                "SELECT id FROM benchmarks WHERE json_extract(body,'$.method_id')=? AND json_extract(body,'$.method_revision')=?",
                (key, rev),
            )
        ]

        def latest_match(case):
            row = self.db.execute(
                "SELECT body FROM runs WHERE benchmark=? ORDER BY seq DESC LIMIT 1",
                (case,),
            ).fetchone()
            if not row:
                return False
            receipt = json.loads(row[0])
            if not receipt["matched"]:
                return False
            for field in ("engine_log_hash", "output_hash"):
                self.bytes(receipt["actual_results"][field])
            return True

        covered = {self.get("benchmarks", case)["target_property"] for case in cases}
        required = {p["name"] for p in c["calculated_properties"]}
        passed = (
            bool(required)
            and required <= covered
            and all(latest_match(case) for case in cases)
        )
        state = "EXECUTABLE_CANDIDATE" if possible else "INCOMPLETE"
        if not c["evidence"]:
            state = "EXTRACTED"
        if decision == "checked" and not possible:
            state = "EVIDENCE_CHECKED"
        if possible and passed:
            state = "REPRODUCED"
        if decision == "approved" and state == "REPRODUCED":
            state = "SCIENTIFICALLY_APPROVED"
        if decision == "rejected":
            state = "REJECTED"
        return dict(
            checks=checks,
            reported_parameters=sum(
                v["status"] == "reported" for v in c["parameters"].values()
            ),
            total_parameters=len(c["parameters"]),
            benchmark_ids=cases,
            missing_parameters=missing,
            dependencies=[c["software"]] if c["software"] else [],
            inputs=c["input_requirements"],
            resources=c["resources"],
            risks=c["limitations"],
            plan=[
                "核对材料与任务定义",
                "补齐 " + ", ".join(missing) if missing else "复核已报告的参数",
                "以登记结构和软件独立执行",
                "按预登记单位及容差比较并记录运行材料",
            ],
            status=state,
            approval=decision if decision in ("approved", "rejected") else "pending",
            candidate_allowed=bool(c["evidence"] and decision != "rejected"),
            production_allowed=state == "SCIENTIFICALLY_APPROVED",
        )

    def review(self, key, rev, decision, reviewer, reason):
        if (
            decision not in ("checked", "approved", "rejected")
            or not reviewer.strip()
            or not reason.strip()
        ):
            raise ValueError("审核需要署名、决定和理由")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current, c = self.latest(key)
            if rev != current:
                raise ValueError("审核版本已过期")
            assessment = self.assessment(c, rev)
            if decision == "approved" and assessment["status"] not in (
                "REPRODUCED",
                "SCIENTIFICALLY_APPROVED",
            ):
                raise ValueError("批准需要完整条件和匹配的复现算例")
            if decision == "checked" and not c["evidence"]:
                raise ValueError("无原文证据")
            self.db.execute(
                "INSERT INTO reviews(id,rev,decision,reviewer,reason) VALUES(?,?,?,?,?)",
                (key, rev, decision, reviewer, reason),
            )

    def package(self, key, production=False):
        rev, c = self.latest(key)
        a = self.assessment(c, rev)
        if not a["production_allowed" if production else "candidate_allowed"]:
            raise ValueError("审核门禁阻止导出")
        p = dict(
            schema_version="1.0",
            method_id=key,
            method_revision=rev,
            consumer="MDWorkbench"
            if c["method_category"].startswith("md_")
            else "QuantumLab",
            engine=c["software"],
            engine_version_constraints=c["software_version"],
            task_type=c["method_category"],
            parameters=c["parameters"],
            required_inputs=c["input_requirements"],
            scientific_assumptions=c["assumptions"],
            evidence_refs=c["evidence"],
            validation_status=a["status"],
            approval_status=a["approval"],
            release="production" if production else "candidate",
            assessment=a,
            **{
                k: c[k]
                for k in (
                    "paper_id",
                    "doi",
                    "target_system",
                    "theoretical_method",
                    "provenance",
                    "method_sources",
                    "workflow_steps",
                    "calculated_properties",
                    "applicability",
                    "limitations",
                    "structure_hash",
                    "formula_links",
                )
            },
        )
        validate("package", p)
        return p

    def benchmark(self, b):
        validate("benchmark", b)
        _, c = self.latest(b["method_id"], b["method_revision"])
        properties = [
            p for p in c["calculated_properties"] if p["name"] == b["target_property"]
        ]
        if (
            b["molecular_system"] != c["target_system"]
            or len(properties) != 1
            or not properties[0]["definition"]
            or properties[0]["unit"] != b["reference_unit"]
        ):
            raise ValueError("算例体系、性质定义或单位与方法不符")
        if c["software"] and c["software_version"]:
            engine = c["software"] + " " + c["software_version"]
            if engine not in b["required_software"]:
                raise ValueError("算例软件或版本不符")
        if b["input_structure"]:
            self.bytes(b["input_structure"])
            if b["input_structure"] != c["structure_hash"]:
                raise ValueError("算例输入与方法版本不符")
        ref = b["reference_source"]
        if ref["kind"] == "literature" and ref["evidence_item_id"] not in {
            e["evidence_item_id"] for e in c["evidence"]
        }:
            raise ValueError("缺少参考值出处")
        self.fixed("benchmarks", b["benchmark_id"], b)

    def run(self, key, result):
        b = self.get("benchmarks", key)
        _, c = self.latest(b["method_id"], b["method_revision"])
        if (
            result["unit"] != b["reference_unit"]
            or result["property"] != b["target_property"]
            or result["system"] != b["molecular_system"]
            or not b["input_structure"]
            or result["structure_hash"] != b["input_structure"]
            or result["method_revision"] != b["method_revision"]
            or result["method_id"] != b["method_id"]
        ):
            raise ValueError("算例条件或单位不符")
        if result["software"] != b["required_software"] or set(
            result["outputs"]
        ) != set(b["expected_outputs"]):
            raise ValueError("运行软件或输出缺项")
        for k in ["engine_log_hash", "output_hash"]:
            if (
                not isinstance(result[k], str)
                or len(result[k]) != 64
                or not all(i in "0123456789abcdef" for i in result[k])
            ):
                raise ValueError(k)
            self.bytes(result[k])
        if (
            not isinstance(result["value"], (int, float))
            or isinstance(result["value"], bool)
            or not math.isfinite(result["value"])
        ):
            raise ValueError("数值无效")
        output = json.loads(self.bytes(result["output_hash"]))
        if output != {
            k: result[k]
            for k in (
                "method_id",
                "method_revision",
                "system",
                "structure_hash",
                "software",
                "property",
                "unit",
                "value",
                "outputs",
            )
        }:
            raise ValueError("结构化结果与原始回执不符")
        error = abs(result["value"] - b["reference_value"])
        matched = (
            error <= b["tolerance"]
            and result["physical_check"] == "passed"
            and bool(result["physical_basis"].strip())
            and result["structure_hash"] == c["structure_hash"]
            and bool(result["reviewer"].strip())
        )
        receipt = dict(
            actual_results=result,
            absolute_error=error,
            matched=matched,
            integrity="checked",
            validation_status="REVIEWED_MATCH" if matched else "FAILED",
        )
        with self.db:
            self.db.execute(
                "INSERT INTO runs(benchmark,body) VALUES(?,?)", (key, encode(receipt))
            )
            args = (b["method_id"], b["method_revision"])
            review = self.db.execute(
                "SELECT decision FROM reviews WHERE id=? AND rev=? ORDER BY seq DESC LIMIT 1",
                args,
            ).fetchone()
            if review and review[0] == "approved":
                self.db.execute(
                    "INSERT INTO reviews(id,rev,decision,reviewer,reason) VALUES(?,?,?,?,?)",
                    (*args, "checked", "system", "新算例运行须重新审核"),
                )

        return receipt

    def diff(self, key, v1, v2):
        texts = [
            json.dumps(
                self.latest(key, v)[1], ensure_ascii=False, sort_keys=True, indent=2
            ).splitlines()
            for v in (v1, v2)
        ]
        return list(
            difflib.unified_diff(*texts, fromfile=str(v1), tofile=str(v2), lineterm="")
        )


def compare(a, b, property_name):
    def conditions(c):
        p = [x for x in c["calculated_properties"] if x["name"] == property_name]
        if len(p) != 1:
            raise ValueError("性质不存在或有多个定义，请分别建卡")
        core = {
            k: c[k]
            for k in (
                "target_system",
                "method_category",
                "software",
                "software_version",
                "theoretical_method",
                "structure_hash",
                "provenance",
            )
        }
        core.update(
            workflow=c["workflow_steps"] or None,
            assumptions=c["assumptions"],
            inputs=c["input_requirements"] or None,
        )
        core.update(definition=p[0]["definition"], unit=p[0]["unit"])
        for k, v in c["parameters"].items():
            core[k] = (
                v["value"]
                if v["status"] != "not_applicable"
                else ("not_applicable", v["rationale"])
            )
        return p[0]["value"], core

    x, left = conditions(a)
    y, right = conditions(b)
    keys = sorted(left.keys() | right.keys())
    missing = [k for k in keys if left.get(k) is None or right.get(k) is None]
    differences = {
        k: [left[k], right[k]] for k in keys if k not in missing and left[k] != right[k]
    }
    if {
        "definition",
        "unit",
        "target_system",
        "method_category",
        "provenance",
    } & differences.keys():
        status = "不可直接比较"
    elif {"definition", "unit", "target_system"} & set(missing):
        status = "信息缺失"
    elif differences:
        status = "条件部分相同"
    elif missing:
        status = "信息缺失"
    elif x != y and x is not None and y is not None:
        status = "文献间冲突（报告值不同，待核对精度与不确定度）"
    else:
        status = "条件相同"
    return dict(status=status, differences=differences, unknown=missing, values=[x, y])
