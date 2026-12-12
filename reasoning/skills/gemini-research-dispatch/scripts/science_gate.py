"""Independent controller records. Worker receipts only establish delivery integrity."""
import ast
import hashlib
import json
import math
import operator
import re
from fractions import Fraction
from pathlib import Path

import research_control as ctrl

LIBRARY = Path(__file__).resolve().parent.parent / "references"
MODULES = {f"Lemma-{letter}1": LIBRARY / f"Lemma-{letter}1.md" for letter in "ABCDE"}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def text_field(record, key):
    return isinstance(record.get(key), str) and bool(record[key].strip())


def check_certificate(cert):
    """Exact rational witnesses or coefficient certificates over a nonnegative orthant."""
    import sympy as sp

    kind = cert["kind"]
    names = cert["variables"]
    if not isinstance(names, list) or not names or len(set(names)) != len(names):
        return False
    if not all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) for name in names):
        return False
    symbols = {name: sp.Symbol(name, nonnegative=True) for name in names}
    values = symbols
    if kind == "rational-witness":
        if set(names) != set(cert["point"]):
            return False
        values = {k: sp.Rational(str(Fraction(v))) for k, v in cert["point"].items()
                  if type(v) in (int, str)}
        if set(values) != set(names) or any(v < 0 for v in values.values()):
            return False
    elif kind != "orthant-polynomial":
        return False

    def expression(node):
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return sp.Integer(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -expression(node.operand)
        if isinstance(node, ast.BinOp):
            a, b = expression(node.left), expression(node.right)
            if isinstance(node.op, ast.Div) and b.is_Rational and b != 0:
                return a / b
            if isinstance(node.op, ast.Pow) and b.is_Integer and 0 <= b <= 32:
                return a ** b
            for cls, op in [(ast.Add, operator.add), (ast.Sub, operator.sub), (ast.Mult, operator.mul)]:
                if isinstance(node.op, cls):
                    return op(a, b)
        raise ValueError("不支持的证书表达式")

    checks = cert["checks"]
    if not isinstance(checks, list) or not checks:
        return False
    for check in checks:
        term = expression(ast.parse(check["expression"], mode="eval").body)
        relation = check["relation"]
        if relation == "eq" and sp.expand(term) == 0:
            continue
        if relation == "ge" and all(c >= 0 for c in sp.Poly(term, *symbols.values()).coeffs()):
            continue
        if relation == "gt" and term.is_positive is True:
            continue
        return False
    return True


def protocol_supported(root, review):
    """Check calibrated ranges and the declared power over the named scenarios only."""
    from counting_budget import evaluate

    path = root / "protocol.json"
    if ctrl.digest(path) != review["protocolSha256"]:
        return False
    data = ctrl.read(path)
    if not data["calibrations"] or not data["scenarios"]:
        return False
    for calibration in data["calibrations"]:
        if not all(text_field(calibration, k) for k in ("observable", "units", "source")):
            return False
        if ctrl.digest(root / calibration["source"]) != calibration["sha256"]:
            return False
        low, high = calibration["calibratedRange"]
        used_low, used_high = calibration["requiredRange"]
        if not all(type(x) in (int, float) and math.isfinite(x)
                   for x in (low, high, used_low, used_high)):
            return False
        if not low <= used_low <= used_high <= high:
            return False
    alpha, power = data["maxFalsePositive"], data["minPower"]
    if not 0 < alpha < power < 1:
        return False
    for scenario in data["scenarios"]:
        if not text_field(scenario, "perturbation") or scenario["design"]["model"] != "fixed-label":
            return False
        result = evaluate(scenario["design"])
        if result["size"] > alpha or result["power"] < power:
            return False
    return True


def reviewed(batch, job, by_id=None):
    """Return only the independently approved claim, bound to the delivery and its evidence."""
    root = batch / "science-reviews" / job["id"].replace(" ", "-")
    try:
        raw = (root / "review.json").read_bytes()
        r = json.loads(raw)
        if not ctrl.accepted(batch, job) or r["delivery"] != ctrl.digest(ctrl.evidence(batch, job)):
            return None
        if r["id"] != job["id"] or not all(text_field(r, k) for k in
                ("claim", "scope", "reviewer", "certificateCorrespondence", "physicalPriors",
                 "stability", "operatorFeasibility", "noiseBudget", "complexity")):
            return None
        certificate = root / "certificate.json"
        if ctrl.digest(certificate) != r["certificateSha256"]:
            return None
        cert = ctrl.read(certificate)
        kinds = {"forall": "orthant-polynomial", "exists": "rational-witness"}
        if kinds[r["quantifier"]] != cert["kind"] or not check_certificate(cert):
            return None
        if cert["statement"] != r["claim"] or cert["domain"] != r["scope"]:
            return None
        if r["decision"] == "approve-scoped-protocol":
            if not protocol_supported(root, r):
                return None
        elif r["decision"] != "approve-model-claim":
            return None
        imports = r["imports"]
        if not isinstance(imports, dict):
            return None
        for key, digest in imports.items():
            if key in MODULES:
                if ctrl.digest(MODULES[key]) != digest:
                    return None
            else:
                if int(key.split()[-1]) >= int(job["id"].split()[-1]):
                    return None
                parent = reviewed(batch, (by_id or {})[key], by_id)
                if not parent or parent["review"] != digest:
                    return None
        return {"claim": r["claim"], "scope": r["scope"], "level": r["decision"], "imports": imports,
                "review": hashlib.sha256(raw).hexdigest()}
    except (OSError, ValueError, TypeError, KeyError, SyntaxError, ArithmeticError):
        return None


def admission(batch, job, by_id):
    """Bind the controller's novelty decision to this question, its lemmas and parent claims."""
    try:
        refs = job["lemma_refs"]
        if not refs or not text_field(job, "novelty_delta") or not text_field(job, "question"):
            return None
        lemmas = {k: ctrl.digest(MODULES[k]) for k in refs}
        parents = {k: reviewed(batch, by_id[k], by_id) for k in job["depends_on"]}
        # Raw reports and worker-selected ancillary files cannot become a reviewed baseline.
        if job.get("inputs") or any(int(k.split()[-1]) >= int(job["id"].split()[-1]) for k in parents):
            return None
        if not all(parents.values()):
            return None
        decision = ctrl.read(batch / "science-admissions" / (job["id"].replace(" ", "-") + ".json"))
        key = tuple(" ".join(job[k].casefold().split()) for k in ("question", "novelty_delta"))
        for previous in by_id.values():
            if int(previous["id"].split()[-1]) < int(job["id"].split()[-1]) and all(
                text_field(previous, k) for k in ("question", "novelty_delta")
            ) and tuple(" ".join(previous[k].casefold().split()) for k in ("question", "novelty_delta")) == key:
                return None
        material = [job["id"], job["question"], job["novelty_delta"], lemmas, parents]
        if decision["decision"] != "advance" or decision["fingerprint"] != fingerprint(material):
            return None
        if not text_field(decision, "nearestResult") or not text_field(decision, "physicalDifference"):
            return None
        parts = [MODULES[k].read_text() for k in refs]
        parts.append(f"主控立项线索（待独立核对）　{decision['nearestResult']}\n拟检验的差异　{decision['physicalDifference']}")
        for key, parent in parents.items():
            path = batch / "science-reviews" / key.replace(" ", "-") / "review.json"
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != parent["review"]:
                return None
            review = json.loads(raw)
            parts.append("\n".join([f"{key}　{parent['level']}　{parent['claim']}", f"适用域　{parent['scope']}",
                                    f"独立裁决　{path}　SHA-256 {parent['review']}",
                                    *(f"{field}　{review[field]}" for field in ("certificateCorrespondence",
                                      "physicalPriors", "stability", "operatorFeasibility", "noiseBudget", "complexity"))]))
        return "\n\n".join(parts)
    except (OSError, ValueError, TypeError, KeyError):
        return None


def refresh_graph(batch, jobs):
    """Materialize certified statements, updating only when membership or evidence changes."""
    nodes = {}
    by_id = {j["id"]: j for j in jobs}
    for job in jobs:
        if not (batch / "science-reviews" / job["id"].replace(" ", "-") / "review.json").exists():
            continue
        result = reviewed(batch, job, by_id)
        if result:
            nodes[job["id"]] = result
    graph = {"kind": "independently-rederived-claims", "claims": nodes}
    target = batch / "science-graph.json"
    if not target.exists() or ctrl.read(target) != graph:
        ctrl.save(target, graph)
    return graph
