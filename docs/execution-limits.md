---
title: Execution limits and serverless deployment
description: Understand RowPlan input budgets, guest memory, deadlines, concurrency and tenant-scoped bindings before deploying an agent executor.
---
# Execution limits and serverless deployment

The table interpreter and the Monty worker enforce different limits. Choose the mode when wiring a host endpoint. Give each call a fresh set of authorized bindings.

| Budget | Table interpreter | Python compute |
| --- | --- | --- |
| Program | 16 KiB in JSON accounting, up to 12 steps | 16 KiB of UTF-8 source |
| Input values | 1 MiB per consumed row stream, 10,000 rows, 64 columns | 1 MiB of JSON input |
| JSON structure | 100,000 nodes, maximum depth 16 | 100,000 nodes, maximum depth 16 |
| Result | 1 MiB for returned arrays | 1 MiB in JSON accounting |
| Execution | Bounded row operations | 0.5 s of guest execution, 8 MB guest memory, recursion depth 64 |
| Printed text | No print operation | 4 KiB collector |

## Host resources and authorization

The byte-oriented request entry points accept at most 2 MiB of incoming JSON. Enforce limits before an MCP or A2A SDK parses a request. Account separately for interpreter startup, network reads, host memory and concurrent requests. A serialized-data limit does not cap process RSS.

The host decides which tenant can read a dataset. Bind only its authorized rows and columns. A model's proposed filter or projection is part of its calculation and confers no access control. Keep network destinations in trusted configuration. When another process holds the data, pass a versioned, tenant-scoped reference to the host that resolves it.

## Retry a read-only computation

For a reproducible retry, reuse an immutable input snapshot and open a new iterator. The interpreter allocates its execution state per invocation. A warm function can reuse its imported library or a compute pool. Shared DataFrames need application-managed consistency if another task can modify them during a read.

## Interpret small-model results

In a local Gemma 3 1B pilot, the schema-constrained fixed-order form answered 4 of 8 development questions and 2 of 6 fresh questions correctly on both fixtures. All 14 forms were accepted. These results are specific to the tested prompts and datasets. The source archive includes the raw responses, scoring scripts and research report. For a business action with a known output shape, validate that shape in the host as well as the proposed query.
