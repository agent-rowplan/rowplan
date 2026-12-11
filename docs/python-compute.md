---
title: Run sandboxed Python on text and nested JSON
description: Use the optional Monty worker to execute short Python programs with JSON inputs, functions and loops. Reuse a worker pool while giving each call a fresh session.
---
# Sandboxed Python compute

Choose compute for work that needs variables, loops or functions. It accepts Monty's Python subset. Install the compute extra on a Python 3.11+ host that can launch the packaged native worker.

```sh
python -m pip install "agent-rowplan[compute]==0.2.0"
```

## Transform a string in memory

```python
from rowplan.compute import compute

assert compute("sorted(set(data.lower().split()))", "Blue red blue") == ["blue", "red"]
```

The host binds one JSON value to `data`. It can be a scalar, list or nested object. End the snippet with the expression whose value the caller should receive. A print statement writes to a bounded collector.

## Write a multi-line computation

```python
from rowplan.compute import compute

program = """
totals = {}
for event in data["events"]:
    name = event["kind"]
    totals[name] = totals.get(name, 0) + 1
totals
"""
events = {"events": [{"kind": "open"}, {"kind": "save"}, {"kind": "open"}]}
assert compute(program, events) == {"open": 2, "save": 1}
```

For repeated calls in a warm host, enter `with compute_pool() as pool:` and pass `pool=pool` to `compute`. Import both functions from `rowplan.compute`. Each checkout receives a fresh session. A pool can serve two calls simultaneously.

## What a program can access

The wrapper supplies JSON and grants no host mounts, external Python functions or network interface. To work with a file or API response, the host can read the authorized content and bind it to `data`. Code that requires arbitrary native packages, npm modules or a shell needs a separately provisioned execution environment. An edge runtime that forbids subprocesses can call the [compute HTTP endpoint](agent-integrations.md).

The guest execution budget is 0.5 seconds with 8 MB of guest memory. Parsing, host memory and request latency have their own costs. [Complete execution limits](execution-limits.md)
