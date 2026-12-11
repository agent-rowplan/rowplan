"""Local timing only. Run with the wheel installed in the current Python environment."""
import json
from math import ceil
from statistics import median
import subprocess
import sys
from time import perf_counter

from rowplan import run


def summary(times):
    return {"n": len(times), "median_ms": round(median(times) * 1e3, 2),
            "p95_ms": round(sorted(times)[ceil(0.95 * len(times)) - 1] * 1e3, 2)}


def sample(job, repetitions):
    times = []
    for _ in range(repetitions):
        start = perf_counter()
        job()
        times.append(perf_counter() - start)
    return summary(times)


if __name__ == "__main__":
    rows = [{"x": n, "paid": n % 2 == 0} for n in range(1000)]
    plan = {"source": "r", "steps": [{"op": "where", "field": "paid", "cmp": "eq", "value": True},
                                     {"op": "sum", "field": "x"}]}
    def execute():
        assert run(plan, {"r": rows}) == 249500
    execute()

    def startup():
        subprocess.run([sys.executable, "-I", "-B", "-c", "import rowplan"], check=True)
    print(json.dumps({"warm_1000_rows": sample(execute, 40),
                      "process_start_import_exit": sample(startup, 15)}, indent=2))
