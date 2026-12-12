"""Replay a declared fixed-count binomial design, or bound two simple Poisson hypotheses."""
import argparse
import json
import math
from pathlib import Path


def evaluate(design):
    if design["model"] == "fixed-label":
        from scipy.stats import binom
        n, cut = design["labels"], design["cut"]
        if type(n) is not int or type(cut) is not int or not 0 <= cut <= n or n <= 0:
            raise ValueError("无效标签数或阈值")
        null, alternative = design["null"], design["alternative"]
        if not (0 <= null <= 1 and 0 <= alternative <= 1):
            raise ValueError("概率必须位于 [0,1]")
        if design["tail"] == "lower":
            size, power = binom.cdf(cut, n, (null, alternative))
        elif design["tail"] == "upper":
            size, power = binom.sf(cut-1, n, (null, alternative))
        else:
            raise ValueError("需指定检验方向")
        return dict(size=float(size), power=float(power), labels=n)
    if design["model"] != "independent-poisson":
        raise ValueError("未知噪声模型")
    # Per-preparation expected detected counts, including each hypothesis's background.
    left, right = design["means0"], design["means1"]
    if not left or len(left) != len(right) or any(not math.isfinite(x) or x < 0 for x in left + right):
        raise ValueError("两假设需要同一组非负有限门均值")
    trials = design["preparations"]
    if type(trials) is not int or trials <= 0:
        raise ValueError("制备次数须为正整数")
    distance = sum((math.sqrt(a)-math.sqrt(b))**2 for a, b in zip(left, right))
    # Equal priors: TV <= sqrt(1-affinity^2); rationalized to avoid cancellation.
    overlap = math.exp(-trials * distance)
    lower = overlap / (2 * (1 + math.sqrt(-math.expm1(-trials * distance))))
    return dict(preparations=trials, squaredRootDistance=distance, bayesErrorLowerBound=lower)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(json.loads(args.design.read_text())), allow_nan=False))
