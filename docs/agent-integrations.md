---
title: Connect MCP, A2A, JavaScript and AWS Lambda
description: Expose RowPlan queries or Python compute as MCP tools, A2A messages and Lambda HTTP endpoints. Call either endpoint from JavaScript using Fetch.
---
# Connect RowPlan to agent frameworks

Choose which execution mode a particular endpoint or server exposes. The HTTP, CLI and protocol adapters return a JSON result containing `ok` plus either `value` or `error`.

| Interface | Table mode | Compute mode |
| --- | --- | --- |
| CLI on stdin | `python -m rowplan run` | `python -m rowplan compute` |
| MCP over stdio | `python -m rowplan mcp` | `python -m rowplan mcp-compute` |
| Lambda handler | `rowplan.api.lambda_handler` | `rowplan.api.compute_lambda_handler` |
| A2A ASGI app | `make_app(base_url)` | `make_app(base_url, compute=True)` |
| JavaScript Fetch helper | `runRowPlan(endpoint, plan, inputs)` | `runCompute(endpoint, code, data)` |

## MCP tools for an agent

Install `agent-rowplan[mcp]` and configure an MCP client to launch `python -m rowplan mcp`. Discovery returns the tool `rowplan_v1` with a schema for its `plan` and `inputs` arguments. Install `agent-rowplan[mcp,compute]` for the compute server. It exposes `compute_python` with `code` and `data`.

To keep rows on the server, use `make_table_server(source, columns, table_factory)` from `rowplan.mcp_server`. It exposes `query_rows` and a schema scoped to the table. Have the factory return a fresh authorized binding on each call.

## A2A agent discovery and messages

Install `agent-rowplan[a2a]` and create the ASGI app with `rowplan.a2a_server.make_app(public_base_url)`. The Agent Card is served at `/.well-known/agent-card.json`. Send a JSON-RPC `SendMessage` request to `/rpc` with the `A2A-Version: 1.0` header. Supply one `application/json` data part with the request object. The reply is an immediate message containing a data part with the result envelope. Use strings for large, exact identifiers because A2A protobuf data parts represent numbers as doubles.

## HTTP and JavaScript

Deploy a Lambda Function URL or API Gateway v2 handler for the desired mode. Send a POST with content type `application/json`. A table request can contain:

```json
{"plan":{"source":"orders","steps":[{"op":"sum","field":"amount"}]},"inputs":{"orders":[{"amount":12},{"amount":7}]}}
```

The response body is `{"ok":true,"value":19}`. A compute request uses a different body:

```json
{"code":"data.upper()","data":"hello"}
```

The source distribution includes `js/client.mjs`. Import the Fetch helper from that file. The endpoint supplies the Python runtime, so a JavaScript client can run on an edge platform. Set authentication and request limits at your gateway. [Serverless hosting considerations](execution-limits.md)
