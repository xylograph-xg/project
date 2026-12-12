"""Check archived search status against the actual enclosure without rewriting evidence."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json
from decimal import Decimal

from theory_lab.npb_step_flux import OUT, write_receipt


def review(record):
    gap = next(record[k] for k in ("target_gap", "target_gap_per_ms", "fractional_target_gap", "gap_target")
               if k in record)
    low, high = (("k_lower", "k_upper") if "k_lower" in record else ("lower", "upper"))
    width = Decimal(str(record[high])) - Decimal(str(record[low]))
    if not width.is_finite() or width < 0 or gap < 0:
        raise ValueError("invalid interval or target")
    return dict(recorded_done=record["done"], active_boxes=record["active_boxes"],
                actual_gap=str(width), target_gap=str(gap), gap_met=width <= Decimal(str(gap)))


def main():
    checks = {}
    index = json.loads((OUT / "reverse-index.json").read_bytes())
    for item in index["items"]:
        path = OUT / item["path"]
        if path.suffix != ".json" or not path.is_file() or path.name == "receipt-status.json":
            continue
        raw = path.read_bytes()
        record = json.loads(raw)
        if isinstance(record, dict) and {"done", "active_boxes"} <= record.keys():
            checks[item["path"]] = dict(sha256=hashlib.sha256(raw).hexdigest(), **review(record))
    invalid = [k for k, row in checks.items() if row["recorded_done"] and not row["gap_met"]]
    write_receipt(OUT/"receipt-status.json", dict(unmet_despite_done=invalid, receipts=checks))
    print(f"{len(checks)} receipts, {len(invalid)} marked done with target unmet")


if __name__ == "__main__":
    main()
