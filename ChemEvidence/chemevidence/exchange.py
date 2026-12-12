"""Lossless import/export of platform receipts; their status remains upstream metadata."""

import json
from pathlib import Path


def receive(db, platform, path):
    key = db.asset(path)
    payload = json.loads(db.bytes(key))
    if platform == "QuantumLab":
        scope = payload["method"]["scope"]
        fields = sorted(payload["properties"])
        if not payload["method"]["engine"] or not payload["parser_version"]:
            raise ValueError("缺少计算引擎或报告解析版本")
    elif platform == "MDWorkbench":
        scope = payload["status"]
        fields = [s["stage"] for s in payload["stages"]]
    elif platform == "ChemRuntime":
        fields = list(payload)
        for row in payload.values():
            if not all(k in row for k in ("job_id", "status", "scientific_validation")):
                raise ValueError("缺少任务验证回执")
        scope = "自由选择的上游参考算例"
    elif platform == "MolRegistry":
        fields = [row["molecule_id"] for row in payload]
        scope = "登记回执；独立的结构对象需按哈希提供"
    else:
        raise ValueError("未知平台")
    if not fields or not scope:
        raise ValueError("空回执")
    meta = dict(platform=platform, sha256=key, scope=scope, fields=fields)
    db.fixed("platform_records", key, meta)
    return meta


def export_record(db, key, path):
    record = db.get("platform_records", key)
    data = db.bytes(record["sha256"])
    with Path(path).open("xb") as f:
        f.write(data)
    return record
