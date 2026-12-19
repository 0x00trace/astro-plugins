"""Summarize one recorded gameplay trace. Input is one frame interval in ms per line."""

import argparse
import json
import math
import sys


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("expected finite positive milliseconds")
    return number


def summarize(lines, budget=None):
    samples = []
    for row, line in enumerate(lines, 1):
        try:
            samples.append(positive(line))
        except ValueError as error:
            raise ValueError(f"invalid frame duration at row {row}") from error
    if not samples:
        raise ValueError("empty trace")
    samples.sort()
    n = len(samples)
    result = {"frames": n, "max_ms": samples[-1]}
    for p in (50, 95, 99):
        result[f"p{p}_ms"] = samples[math.ceil(p * n / 100) - 1]
    if budget is not None:
        result["over_budget"] = sum(ms > budget for ms in samples)
        result["budget_ms"] = budget
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-ms", type=positive)
    args = parser.parse_args()
    try:
        result = summarize(sys.stdin, args.budget_ms)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
