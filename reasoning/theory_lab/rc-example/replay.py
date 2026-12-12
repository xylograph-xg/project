"""A public synthetic RC experiment. Outputs brackets between actual sample times."""
if not __debug__:
    raise RuntimeError("Scientific checks require Python without -O or -OO")

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def crossing(load_ohm, sample_seconds, steps_per_second):
    # Simulated circuit B: integrate charge in coulombs from a 1 V initial state.
    capacitance = 50e-6
    charge = capacitance
    dt = 1 / steps_per_second
    stride = round(sample_seconds * steps_per_second)
    for step in range(1, 2 * steps_per_second + 1):
        voltage = charge / capacitance
        current = voltage / 20000
        if load_ohm is not None:
            current += voltage / load_ohm
        charge -= current * dt
        if step % stride == 0 and charge <= capacitance / 2:
            return [(step - stride) * dt, step * dt]
    raise ArithmeticError("half crossing was not observed")


def compatible(predictions, bracket, tolerance):
    low, high = bracket
    return [name for name, t in predictions.items() if low - tolerance <= t <= high + tolerance]


def main():
    protocol = json.loads((ROOT / "protocol.json").read_text())
    rule = protocol["rule"]
    cases = []
    for condition in protocol["test"]["conditions"]:
        predictions = rule["predictions_seconds"][condition["label"]]
        for sample in protocol["test"]["readout_seconds"]:
            bracket = crossing(condition["load_ohm"], sample, 100000)
            fine = crossing(condition["load_ohm"], sample, 200000)
            if max(abs(x - y) for x, y in zip(bracket, fine)) > 1e-12:
                raise ArithmeticError("halving integration step changed the observed bracket")
            matches = compatible(predictions, bracket, rule["tolerance_seconds"])
            cases.append(dict(condition=condition["label"], sample_s=sample, bracket_s=bracket,
                              compatible=matches))
    failed = compatible(rule["predictions_seconds"]["loaded"], [.50, .505], .0001)
    assert not failed
    print(json.dumps(dict(source="open synthetic circuit B", cases=cases,
                          inconsistent_readout={"bracket_s": [.50, .505], "compatible": failed}),
                     indent=2))


if __name__ == "__main__":
    main()
