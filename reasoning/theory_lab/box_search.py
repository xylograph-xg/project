"""Best-first minimization with a feasible witness and an explicit child-box budget."""
from heapq import heappop, heappush
from itertools import count
import math

import numpy as np


def search_boxes(root, budget, gap, bound, best, objective, probe=None, *, every=1, warmup=0):
    """Yield checkpoints and a terminal state. A split always evaluates both children."""
    span = root[1] - root[0]
    if budget < 0 or gap < 0 or not math.isfinite(gap) or not np.isfinite(root).all() or np.any(span < 0):
        raise ValueError("invalid box, gap or budget")
    heap = []
    serial = count()
    evaluated = 0
    floor = math.inf

    def insert(box):
        nonlocal floor
        score = float(bound(*box))
        if math.isnan(score) or score == -math.inf:
            raise ValueError("invalid box bound")
        if objective(best) - score <= gap:
            floor = min(floor, score)
        else:
            heappush(heap, (score, next(serial), box))

    insert(root)
    while True:
        upper = float(objective(best))
        if not math.isfinite(upper):
            raise ValueError("missing finite witness")
        while heap and upper - heap[0][0] <= gap:
            floor = min(floor, heappop(heap)[0])
        lower = min(floor, heap[0][0] if heap else math.inf)
        if lower > upper:
            raise ArithmeticError("box lower bound exceeds feasible witness")
        if not heap:
            reason = "gap_met"
        elif evaluated + 2 > budget:
            reason = "budget_exhausted"
        else:
            reason = "running"
        if reason != "running" or evaluated % 100 == 0:
            yield evaluated, lower, len(heap), best, dict(done=not heap, stop_reason=reason)
        if reason != "running":
            return
        _, _, box = heappop(heap)
        mid = box.mean(axis=0)
        width = np.divide(box[1] - box[0], span, out=np.zeros_like(mid), where=span > 0)
        axis = np.argmax(width)
        if not box[0, axis] < mid[axis] < box[1, axis]:
            raise ArithmeticError("cannot resolve box at machine precision")
        if probe and (evaluated < warmup or evaluated % every == 0):
            candidate = probe(mid)
            if candidate is not None and objective(candidate) < upper:
                best = candidate
        for side in (0, 1):
            child = box.copy()
            child[side, axis] = mid[axis]
            insert(child)
        evaluated += 2
