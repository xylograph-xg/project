"""Optional one-source desktop extraction. No dispatch on import, demo or startup."""

import json
import sys

import pymupdf
from jsonschema import Draft202012Validator

from .core import digest, encode, norm
from .spec import MD, QC, ROOT, S, enum, obj

FACT = obj(
    field=enum(*sorted(set(QC + MD))),
    value=S,
    quote={"type": "string", "minLength": 15},
    page={"type": "integer", "minimum": 1},
    provenance=enum("performed", "proposed", "cited"),
)
FACTS = {"type": "array", "items": FACT, "maxItems": 40}
PROMPT = (
    "阅读附件的正文或 SI，提取 OLED 计算方法的参数候选。只使用实际看到的材料。page 为从 1 起的 PDF 物理页码。每条 quote 是该页连续逐字原文，至少 15 字符。用 provenance 区分实际执行、仅建议及引述。缺失字段跳过。只返回符合以下 Schema 的 JSON 数组。\n"
    + encode(FACTS)
)


def desktop_client(db):
    sys.path.insert(0, str(ROOT.parent / "tools/codex_web_client"))
    from codex_web_client.api import Client

    return Client(state_dir=db.root / "model-client")


def extract(db, source_id, max_turns, send=False, client=None):
    src = db.get("sources", source_id)
    key = digest(encode([src, PROMPT, "high"]).encode())
    data = db.bytes(src["pdf_hash"])
    if not send:
        return dict(
            key=key, source=src, max_turns=max_turns, requested_turns=1, dispatch=False
        )
    if max_turns < 1:
        raise ValueError("需要明确的累计调用上限")
    db.db.execute(
        "CREATE TABLE IF NOT EXISTS extraction(key TEXT PRIMARY KEY, state TEXT, receipt TEXT)"
    )
    with db.db:
        db.db.execute("BEGIN IMMEDIATE")
        row = db.db.execute(
            "SELECT state,receipt FROM extraction WHERE key=?", (key,)
        ).fetchone()
        if not row:
            if (
                db.db.execute("SELECT count(*) FROM extraction").fetchone()[0]
                >= max_turns
            ):
                raise ValueError("累计调用上限已到")
            if client is None:
                client = desktop_client(db)
            db.db.execute("INSERT INTO extraction VALUES(?,'reserved',NULL)", (key,))
    if row and not row[1]:
        return dict(key=key, state="待核对原回执", dispatched_again=False)
    if row:
        receipt = json.loads(row[1])
    else:
        receipt = client.document_turn(
            PROMPT, db.assets / src["pdf_hash"], profile="high"
        )
        with db.db:
            db.db.execute(
                "UPDATE extraction SET state=?,receipt=? WHERE key=?",
                (receipt["state"], encode(receipt), key),
            )
    result = dict(
        key=key,
        source_id=source_id,
        state=receipt["state"],
        model=receipt.get("model"),
        response_id=receipt.get("id"),
        reserved_turns=1,
        monetary_cost=None,
        cost_basis="桌面回执未提供金额",
    )
    if receipt["state"] == "answered":
        facts = json.loads(receipt["answer"])
        Draft202012Validator(FACTS).validate(facts)
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            for fact in facts:
                pg = fact["page"]
                if (
                    pg > len(doc)
                    or len(norm(fact["quote"])) < 15
                    or norm(fact["quote"]) not in norm(doc[pg - 1].get_text())
                ):
                    raise ValueError("模型候选的引文无法定位")
        result["proposals"] = facts
    return result
