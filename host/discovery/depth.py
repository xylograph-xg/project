"""Integer sensitivity problems over the frozen pulse model."""
import re
from fractions import Fraction

from inference_graph import fingerprint

from .physics import in_branch, require, slopes, validate, verify


def domain(x, branch, field, index):
    for value in range(1, 101):
        trial = dict(x)
        trial[field] = x[field][:]
        trial[field][index] = value
        if in_branch(trial, branch):
            yield value, trial


def scan(x, branch, axis, calculate=slopes):
    return scan_counted(x, branch, axis, calculate)[0]


def scan_counted(x, branch, axis, calculate=slopes):
    """Maximal consecutive runs with strictly negative slope product."""
    runs, count = [], 0
    for value, trial in domain(x, branch, axis["field"], axis["index"]):
        count += 1
        left, right = map(Fraction, calculate(trial))
        if left * right < 0:
            if runs and runs[-1][1] == value - 1:
                runs[-1][1] = value
            else:
                runs.append([value, value])
    return runs, count


def signature(x, branch, axis):
    field, index = axis["field"], axis["index"]
    rest = dict(x)
    rest[field] = x[field][:]
    rest[field][index] = None
    return fingerprint([branch, axis, rest])


def numerator_reference(x, branch, axis):
    """For a single varied coordinate, each pair contributes at most a quadratic."""
    field, index = axis["field"], axis["index"]

    def numerator(trial, optical):
        weights = trial["n"]
        if optical:
            weights = [n*k*q*d for n, k, q, d in zip(weights, trial["k"], trial["q"], trial["D"])]
        total = sum(weights)
        energy = sum(w*e for w, e in zip(weights, trial["E"]))
        return sum(w*k*(energy - total*e) for w, k, e in zip(weights, trial["k"], trial["E"]))

    reference = {}
    for optical, label in enumerate(("survivors", "photons")):
        values = []
        for value in (0, 1, 2):
            # Algebraic interpolation only. No division, even at an excluded zero.
            trial = dict(x)
            trial[field] = x[field][:]
            trial[field][index] = value
            values.append(numerator(trial, optical))
        c, first, second = values
        a = (second - 2*first + c) // 2
        b = first - c - a
        for value, trial in domain(x, branch, field, index):
            require((a*value + b)*value + c == numerator(trial, optical), "单变量分子复核失败")
        reference[label] = dict(a=a, b=b, c=c, discriminant=b*b-4*a*c if a else None)
    return reference


def control(x, axis):
    """Pre-register a one-count change at the high-energy end, away from the scan axis."""
    i = len(x["n"]) - 1
    if axis == dict(field="n", index=i):
        i -= 1
    old = x["n"][i]
    return dict(index=i, value=old + 1 if old < 100 else old - 1)


def compare(task, original, calculate=slopes):
    x, branch, axis = task["fixed"], task["branch"], task["axis"]
    change = task["population_control"]
    require(change == control(x, axis), "布居对照与预登记不一致")
    trial = dict(x, n=x["n"][:])
    trial["n"][change["index"]] = change["value"]
    other = scan(trial, branch, axis, calculate)
    common = [[max(a, c), min(b, d)] for a, b in original for c, d in other
              if max(a, c) <= min(b, d)]
    def points(ranges):
        return {v for a, b in ranges for v in range(a, b + 1)}
    first = min(points(original) ^ points(other), default=None)
    return dict(population_control=change, control_ranges=other, common_ranges=common, first_change=first)


def comparison_instruction(task):
    change = task["population_control"]
    return (
        f"另做布居稳健性对照。把 n[{change['index']}] 固定改为 {change['value']}，其余条件不变，"
        "在对照组重新扫描同一个变量。对两组都要推导两条斜率的分子多项式，"
        "从成对展开和矩公式交叉验证，说明分母正性、抵消项、合法域和临界点。"
        "candidate 再增加三个顶层字段：control_ranges 是对照组严格异号的全部极大整数闭区间，"
        "common_ranges 是两组异号区间的交集，均与 opposite_ranges 格式相同。"
        "first_change 是两组严格异号判定不同的最小合法整数，若无则为 JSON null。"
        "若有差异，给出该点两组斜率的精确值并证明最小性，否则证明全域等价。"
        "说明何种测量可区分两种解释。不得推广到连续参数或真实材料。"
        "example、kind、baseline_slopes 和 opposite_ranges 始终按原组填写，"
        "有理数允许保留未约分整数比，禁止使用近似数判断符号。"
    )


def instruction(task):
    axis = task["axis"]
    field, index = axis["field"], axis["index"]
    return (
        f"深入研究。以 fixed 为基准，单独改变 {field}[{index}]（下标从0开始），"
        f"遍历1到100的整数，只保留分支 {task['branch']} 允许的点。"
        "flat 要求 q、D 各恒定，response 要求 q 恒定且 D 严格递增，yield 要求 D 恒定且 q 不全相同。"
        "先推导两条导数分子的低次多项式和符号分界，检查根、退化点、相邻整数与两个端点。"
        "新增必填字段 opposite_ranges，按升序列出所有严格异号的极大连续整数闭区间，"
        "格式为二维整数数组，空集用 []。example 仍逐项复制 fixed，kind 只描述基准点。"
        "另附必填字段 baseline_slopes，依次填写基准点存活、光子斜率的两个精确分数字符串，"
        "格式如 [\"-2/3\",\"0\"]，单位 meV/us。交叉相乘检查每次约分，统一缩放权重前后斜率须一致。"
        "claim 和推导中的数值须与该字段相符。"
        "解释为何边界成立，给出至少一个可推翻判断的检验。仅主张这个离散域内的结果。"
    )


def valid_ranges(ranges):
    return isinstance(ranges, list) and len(ranges) <= 50 and all(
        isinstance(pair, list) and len(pair) == 2 and all(type(v) is int for v in pair)
        and 1 <= pair[0] <= pair[1] <= 100 for pair in ranges
    )


def validate_answer(candidate, task):
    if "axis" not in task or not isinstance(candidate, dict) or candidate.get("result") == "none":
        return validate(candidate, task)
    base = dict(candidate)
    if task.get("require_baseline"):
        pair = base.pop("baseline_slopes", None)
        require(isinstance(pair, list) and len(pair) == 2 and all(
            isinstance(v, str) and re.fullmatch(r"-?[0-9]{1,48}(?:/[1-9][0-9]{0,47})?", v)
            for v in pair
        ), "baseline_slopes 须给出两个精确分数字符串")
    require(valid_ranges(base.pop("opposite_ranges", None)), "须提交整数闭区间列表 opposite_ranges")
    if "population_control" in task:
        for field in ("control_ranges", "common_ranges"):
            require(valid_ranges(base.pop(field, None)), "缺少或无效的整数闭区间 " + field)
        first = base.pop("first_change", False)
        require(first is None or (type(first) is int and 1 <= first <= 100), "first_change 必须是整数或 null")
    validate(base, task)


def evaluate(candidate, task):
    if isinstance(candidate, dict) and candidate.get("result") == "none":
        validate_answer(candidate, task)
        return dict(status="none", reason=candidate["reason"])
    if "axis" not in task:
        return verify(candidate, task)
    validate_answer(candidate, task)
    base = dict(candidate)
    proposed = base.pop("opposite_ranges")
    baseline = base.pop("baseline_slopes", None)
    if "population_control" in task:
        submitted = {k: base.pop(k) for k in ("control_ranges", "common_ranges", "first_change")}
    checks = verify(base, task)
    axis = task["axis"]
    expected, count = scan_counted(task["fixed"], task["branch"], axis)
    checks["sweep"] = dict(axis=axis, branch=task["branch"], integers=[1, 100], opposite_ranges=expected)
    if baseline is not None:
        checks["scan_points"] = count
    if baseline is not None and [str(Fraction(v)) for v in baseline] != checks["exact"]:
        checks.update(status="refuted", reason="基准斜率与独立有理数复算不符，检查分数约简和公共权重缩放")
    elif proposed != expected:
        checks.update(status="refuted", reason="严格异号区间与逐点有理数复算不符")
    elif checks["status"] == "proved":
        checks["reason"] = "基准点与指定分支内所有合法整数逐点有理数验证"
    if "population_control" in task:
        comparison = compare(task, expected)
        checks["sweep"]["comparison"] = comparison
        if "scan_points" in checks:
            checks["scan_points"] *= 2
        if checks["status"] == "proved":
            wrong = next((k for k, v in submitted.items() if comparison[k] != v), None)
            if wrong:
                checks.update(status="refuted", reason="布居对照与逐点精确复算不符 " + wrong)
            else:
                checks["reason"] = "两组合法整数域逐点有理数复核，含异号区间、交集与首个差异点"
    return checks
