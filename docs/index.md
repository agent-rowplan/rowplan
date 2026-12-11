---
title: Bounded data queries and Python compute for AI agents
description: Run bounded JSON queries and sandboxed Python computations for AI agents. Learn how to bind data, validate model output and integrate RowPlan with MCP, A2A and serverless hosts.
---
# Run agent-generated computations with RowPlan

RowPlan is a Python library for executing small computations inside an agent application. The host supplies data in memory and chooses the execution mode. An agent can filter a private orders table using a JSON query or write a short Python program to transform text or a nested document.

| If the user asks for… | Give the agent… |
| --- | --- |
| “What is the total amount for paid orders?” | A column-specific [JSON query form](query-language.md). The host can keep the records outside the model's prompt. |
| “Put these build tasks in dependency order.” | [Python compute](python-compute.md). A fresh Monty session accepts JSON as input and returns the last expression. |
| “Process this stream of records.” | A host-owned [NDJSON stream or row iterator](data-sources.md). Apply filters and a limit as the records arrive. |
| “Run this calculation from another agent.” | An [MCP tool, A2A agent or HTTP endpoint](agent-integrations.md) that exposes the chosen computation. |

The table interpreter runs on Python 3.10+ with zero runtime dependencies. Compute uses an optional native worker on Python 3.11+. Both modes have per-call data budgets. Your application grants access to the data and sets its process and request limits. [Execution limits and deployment](execution-limits.md)

[Install RowPlan and run your first query](quickstart.md)
