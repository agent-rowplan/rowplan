# RowPlan

RowPlan runs short, read-only data transformations submitted by an agent. A Python host grants a table to one invocation. The agent supplies JSON. The interpreter can filter, project, sort, take rows, count, sum and extract a column. The core uses Python's standard library and runs in memory.

For a small model, start with the **query form**. The model fills in an answer kind and any filters, sort order or limit. The host compiles the form to the same seven-operation language used by the pipeline interface. See `RESEARCH.md` for the measured accuracy, scope of the interpreter and alternatives for general coding tasks.

## Install

Use Python 3.10 or newer for table queries. The optional Python compute worker requires Python 3.11+. To install the published release:

```powershell
python -m pip install agent-rowplan==0.2.0
```

A source checkout installs with `python -m pip install .`. Select optional integrations with `agent-rowplan[mcp]`, `agent-rowplan[a2a]`, `agent-rowplan[pandas]` or `agent-rowplan[compute]`. The Python import name is `rowplan`.

## Documentation

Start with the installation guide, then choose the JSON query language or Python compute for your task. [RowPlan documentation](https://agent-rowplan.github.io/rowplan/) · [Quickstart](https://agent-rowplan.github.io/rowplan/quickstart/) · [Python compute](https://agent-rowplan.github.io/rowplan/python-compute/)

From a source checkout, install `mkdocs==1.6.1` and run `python -m mkdocs serve` to browse the documentation locally.

## Computations beyond tables

Use the optional **compute** extra for text, nested documents, algorithms, branching and loops. It uses Monty's Python subset. Install with Python 3.11+ on a host that can launch its packaged native worker.

```powershell
python -m pip install "agent-rowplan[compute]==0.2.0"
```

```python
from rowplan.compute import compute

words = compute("sorted(set(data.lower().split()))", "Blue red blue")
assert words == ["blue", "red"]
```

The agent gets one variable, `data`. It can be a string, number, boolean, null, list or nested object with string keys. The last Python expression supplies the result and must fit the same JSON value contract. The host can pass a file's decoded contents or an API response as `data`. For example, this snippet calculates dependency order using a graph supplied as a JSON object.

```python
program = """
remaining = dict(data)
order = []
while remaining:
    ready = sorted(name for name, deps in remaining.items()
                   if all(dep in order for dep in deps))
    if not ready:
        raise ValueError("Missing dependency or cycle")
    for name in ready:
        order.append(name)
        remaining.pop(name)
order
"""
assert compute(program, {"ship": ["test"], "test": ["build"], "build": []}) == ["build", "test", "ship"]
```

Each call checks out a fresh session. For repeated calls in one warm worker, enter `with compute_pool() as pool:` from `rowplan.compute` and pass `pool=pool` to `compute`. The pool admits two simultaneous sessions. Configure deployment concurrency for the number of pools you create.

The compute request is `{"code": "...", "data": ...}`. Host-selected entry points are available through `rowplan compute` over stdin, `rowplan mcp-compute` over MCP stdio, `rowplan.api.compute_lambda_handler` over HTTP and `make_app(base_url, compute=True)` over A2A. The Fetch helper `runCompute(endpoint, code, data)` calls the compute HTTP endpoint. Install the respective protocol extras alongside compute when serving MCP or A2A.

Source is capped at 16 KiB. Input and returned JSON values each have a 1 MiB budget, plus node and nesting limits. Each feed gets 0.5 seconds of interpreter execution time, an 8 MB guest memory budget and recursion depth 64. The 4 KiB print collector keeps guest prints off the protocol channel. The result comes from the final expression. These budgets apply to guest execution and JSON values. Pool startup, decoding, process RSS and overall request latency also need host limits.

The wrapper grants no host mounts, network interface or external functions. The host can explicitly offer a named tool for an approved data source or package-backed operation. For full CPython, Node, arbitrary pip/npm packages or shell commands, route to a separately provisioned worker with the required runtime and dependencies. For an edge platform that forbids subprocesses, call the compute endpoint on a worker-capable host.

The small-model experiment in `RESEARCH.md` measured table questions. Accuracy on general programming tasks is unmeasured.

## First table query

```python
from rowplan import run
from rowplan.query import compile_query, query_prompt, query_schema

columns = {"region": "text", "amount": "number"}
orders = [{"region": "west", "amount": 12}, {"region": "east", "amount": 7}]

# Supply the prompt and schema to a model that supports constrained decoding.
prompt = query_prompt("Total amount for the west region?", columns)
schema = query_schema(columns)

# Example model response
query = {
    "answer": {"kind": "sum", "field": "amount"},
    "filters": [{"field": "region", "cmp": "eq", "value": "west"}],
}
plan = compile_query(query, source="orders", fields=columns)
print(run(plan, {"orders": orders}))  # 12
```

The model only needs the source description and column types. The host can retain all rows outside the prompt. Bind only the rows and columns the caller may access. A filter, projection or limit supplied by a model is a computation and provides no access control.

## The language

A v1 plan has two keys. `source` names a binding owned by the current invocation. `steps` is an ordered array. An empty array returns the rows as supplied.

| Step | Arguments | Result |
| --- | --- | --- |
| `where` | `field`, `cmp`, `value` | Keep rows that satisfy a comparison. Comparisons are `eq ne gt gte lt lte`. |
| `select` | `fields` | Keep these columns in the specified order. |
| `sort` | `field`, `order` | Stable sort on one text or numeric column, `asc` or `desc`. |
| `take` | `n` | Consume at most this many rows from the preceding step. |
| `count` | none | Finish with a row count. |
| `sum` | `field` | Finish with a numeric total. |
| `pluck` | `field` | Finish with an array containing the field from each row. |

The query form accepts `answer` plus optional `filters`, `sort` and `limit`. Its execution order is filter → sort → limit → answer. Multiple filters are ANDed. Answer kinds are `count`, `sum`, `values`, `columns` and `rows`. The full pipeline can also express take-before-sort and other step orderings. To generate a pipeline directly, use `plan_schema(["orders"], fields=list(columns))`.

Call `validate(plan, fields=columns)` for a data-free check. `compile_query` also validates its plan. Unknown operations, arguments, out-of-scope columns and steps following a terminal operation raise `PlanError`. Its `as_dict()` returns a code, a path and a message. For example, referring to a dropped column produces code `field` and a path such as `$.steps[1].field`. An authorized host may present the error for one repair attempt. A plausible plan with the wrong meaning can pass every structural check.

### Data semantics

Rows have one consistent set of distinct nonempty string keys. Schema discovery normally peeks at the first row. Bind `Table(rows, ("region", "amount"))` for known columns, including empty tables. An empty table with unknown columns supplies no evidence for validating initial field names. Nested JSON values pass through select and pluck. Comparisons operate on scalar cells. Text comparison uses Unicode code point order. Numeric equality treats 1 and 1.0 as equal and distinguishes booleans. Equality distinguishes null from other types. Ordered comparisons and sorting require comparable text or numbers. Sum rejects nulls and booleans. On empty input, sum and count return zero. Use integer minor units for exact currency totals.

Filtering, projection, take, count and sum can consume an iterator incrementally. Sort buffers the consumed rows. Returning rows or a column materializes the bounded result. A source with declared columns and `take(0)` can finish without reading data. Validation of actual row shape happens when that row is consumed.

### Enforced limits

| Scope | Default per invocation |
| --- | --- |
| Plan | 16 KiB in the interpreter's JSON accounting and 12 steps |
| Source | 10,000 consumed rows and 64 columns per row |
| Data values | 1 MiB aggregate JSON accounting, 100,000 nodes and depth 16 per consumed data stream |
| Result | 1 MiB of compact UTF-8 JSON for returned arrays |
| Byte-oriented request entry points | 2 MiB of incoming JSON before decoding |
| Column and source names | 128 characters |
| Numbers | Finite floats and portable JSON integers between −(2⁵³−1) and 2⁵³−1 |

Quotes, escaped characters, keys and row separators consume the byte budget. A million UTF-8 bytes of caller data can occupy substantially more Python heap memory. The deployment owns process RSS, wall-clock time, request concurrency and protocol ingress limits.

## Host data and I/O

```python
from io import BytesIO
from rowplan import Table, run
from rowplan.inputs import csv_rows, dataframe_rows, https_json_rows, json_rows, ndjson_rows

plan = {"source": "data", "steps": [{"op": "sum", "field": "amount"}]}
stream = BytesIO(b'{"amount":5}\n{"amount":8}\n')
print(run(plan, {"data": ndjson_rows(stream, fields=["amount"])}))  # 13
```

| Host value | Binding |
| --- | --- |
| In-memory JSON records | Bind the Python list directly. Use `Table(iterable, fields)` for a trusted iterator. |
| pandas DataFrame | `dataframe_rows(df)` consumes rows with `itertuples`. The index is omitted. Missing pandas values become null and dates become ISO strings. Normalize application-specific types such as Decimal explicitly. |
| Open JSON file or downloaded document | `json_rows(binary_file, path=("payload", "items"))` reads a bounded document and selects the configured row array. A single record can be passed as a one-row list. |
| Open CSV | `csv_rows(binary_file)` supports quoted records and preserves cells as strings. Type conversion is a host schema decision. |
| NDJSON, finite or live stream | `ndjson_rows(binary_file, fields=...)` reads bounded lines on demand. Own and close the stream in the host. A socket or producer needs a host deadline. |
| Internet data | `https_json_rows(configured_url, path=...)` fetches bounded JSON over verified HTTPS. Redirects are disabled. The trusted host chooses the exact endpoint before binding the result. |

Use a fresh stream or iterator per call. Concurrent invocations can reuse a read-only list or DataFrame if its owner keeps it stable. A model can neither install a library nor construct a path or URL in the language.

## JavaScript and serverless

A JavaScript host sends the same JSON envelope using the included Fetch client. It needs an accessible Python endpoint running the interpreter. The JS host needs no npm packages or Python subprocess. Python hosts call `run` directly.

```javascript
import { runRowPlan } from "./js/client.mjs";

const value = await runRowPlan(endpoint, {
  source: "orders",
  steps: [{ op: "sum", field: "amount" }]
}, { orders: [{ amount: 12 }, { amount: 7 }] });
```

`rowplan.api.lambda_handler` accepts POST events in the AWS Function URL / API Gateway payload v2 format. A host that already authenticated and parsed a request can call `rowplan.api.execute(request)`. Both accept `{"plan": ..., "inputs": ...}` and return a payload containing `ok` and either `value` or `error`. The HTTP wrapper also sets the status code. Deploy the wheel with the function, set a function deadline and memory limit, and configure access at your gateway. Run private data through server-side bindings when the caller only needs opaque source names. Separate serverless processes cannot exchange a live DataFrame pointer. Use a tenant-scoped object reference or transfer data explicitly.

The CLI uses the same envelope on stdin. No script file is required.

```powershell
'{"plan":{"source":"r","steps":[{"op":"count"}]},"inputs":{"r":[{"x":3}]}}' | python -m rowplan run
python -m rowplan schema
```

## Agent protocols

**MCP.** Install the MCP extra. Configure the client to launch `python -m rowplan mcp` over stdio. Discovery exposes `rowplan_v1` with its input schema. Each tool call supplies a plan and inline rows. For private host-side data, use `rowplan.mcp_server.make_table_server("orders", columns, table_factory)`. The server advertises `query_rows` with a column-specific query schema. The trusted factory supplies a fresh table for that authorized MCP session. Serve the returned SDK server with the SDK's stdio transport, as in `rowplan.mcp_server.serve`.

**A2A.** Install the A2A extra. `rowplan.a2a_server.make_app(public_base_url)` creates a Starlette ASGI app. It serves the Agent Card at `/.well-known/agent-card.json` and the A2A 1.0 JSON-RPC endpoint at `/rpc`. Send `SendMessage` with header `A2A-Version: 1.0` and one `application/json` data part containing the inline request. The immediate agent reply has one data part with the result envelope. Protocol discovery and message handling use the official SDK. This agent implements synchronous computation. Streaming data ingestion happens inside the executor. Long-lived A2A tasks and resumable data streams are outside this release. Protobuf data parts use doubles for numbers, so transmit exact large identifiers as text.

For both SDK transports, limit message size **before** the SDK parses it. Set authentication, tenant scoping and request rate limits at the hosting boundary. The provided inline transports only read the records the caller supplied.

## Build and verify

```powershell
uv build
python -m pip install ".[mcp,a2a,pandas]"
python -m unittest discover -s tests -v
```

Node 18+ runs the Fetch integration check. The tests cover concurrent calls, bounded streaming, copy isolation, semantic errors, data adapters and protocol round trips. `evaluation/` contains the prompts, local inference harness, raw answers and deterministic oracles. The optional `examples/monty_compute.py` demonstrates in-memory Python execution with Monty on a host that supports its worker binary.
