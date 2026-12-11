# Executing agent-generated computations in serverless applications

## Decision

Use RowPlan for bounded transformations over records a host has already authorized. Give small models a column-specific query form and compile their answers into a seven-operation pipeline. For a coding agent that needs loops, expressions or algorithms beyond that pipeline, use an existing sandboxed interpreter. The project includes a working example with Pydantic Monty. Workloads that need arbitrary CPython wheels, Node modules or a shell belong in a separately provisioned worker with a prepared environment.

The choice depends on the workload. The new code here earns its place through request-scoped table bindings, explicit data limits, structured errors, and a model-facing form that eliminates operator ordering from common queries. A novel text grammar would add a parser, escaping rules and another syntax for a model to learn.

## The six engineering problems

| Problem | Decision in this implementation | Remaining responsibility |
| --- | --- | --- |
| Host Python evaluation | Parse JSON and dispatch only seven known operations. Programs contain data and field names. There is no instruction for invoking a host function. | The interpreter runs in the host process. The host and its adapters are trusted. A separate worker provides an independent containment boundary where required. |
| Temporary script files | Accept Python objects, UTF-8 request bodies or stdin. Return ordinary values or a JSON result envelope. | A deployment packages the library once. The Monty alternative also accepts code in memory and has its own native-worker requirements. |
| Simultaneous agents | Allocate the validation budget, pipeline and source map per call. Copy consumed JSON values. Run 128 overlapping work items with the same binding name in the test suite. | Create a fresh stream cursor per caller. Scope remote object references to the authenticated tenant and run. A shared mutable DataFrame still needs a stable snapshot or owner-managed synchronization. |
| Python, JS and packages | Run one reference interpreter. JavaScript can call it with Fetch. The core wheel has zero runtime dependencies. Deploy optional protocol and DataFrame packages once. | A JS-only edge isolate needs a reachable executor. Extra Python/npm packages for arbitrary code require a compatible prebuilt environment. |
| MCP and A2A | Expose a schema-discoverable MCP tool and an A2A immediate-message agent through their official SDKs. Both delegate execution to the same engine. | MCP discovery and A2A messaging define interoperability. Authentication, tenant isolation and gateway quotas belong to the deployment. |
| DataFrames, files, streams and internet | Bind data by name. Adapters cover row arrays, pandas, CSV, JSON, NDJSON, open binary streams and a fixed HTTPS JSON source. | JSON values have a limited type system. Normalize timestamps, nulls, decimals and binary identifiers deliberately. Route large columnar datasets to a columnar engine. |

A typical production request has four steps. The host authenticates the caller and chooses the permitted dataset. The model receives the schema for the permitted columns. The host validates and runs the proposed computation. It returns the minimum result the consuming application needs. If an agent only needs a total, it can receive one number while the source records stay outside its context window. The MCP bound-table factory implements that data flow.

## What existing work supports

**Constrain the decoder where syntax is expensive.** PICARD rejected inadmissible next tokens during text-to-SQL decoding and improved results on Spider and CoSQL. This supports trying constraints on a small formal language. Its measurements concern fine-tuned models and SQL datasets. RowPlan needs its own task-level evidence. [Scholak, Schucher and Bahdanau, EMNLP 2021](https://aclanthology.org/2021.emnlp-main.779/)

**Measure structure and meaning independently.** JSONSchemaBench studies constraint coverage, generation efficiency and output quality. A decoder can accept a schema while implementing only part of it. RowPlan therefore validates again at execution time. The Berkeley Function Calling Leaderboard uses structural and executable checks. That motivated testing both acceptance and answer correctness with independent data fixtures. [JSONSchemaBench](https://arxiv.org/abs/2501.10868) · [Berkeley function-calling evaluation](https://gorilla.cs.berkeley.edu/blogs/8_berkeley_function_calling_leaderboard.html)

**Provide an expressive path for real coding.** CodeAct demonstrated benefits from executable actions that combine reasoning, computation and tool calls across its studied tasks. Its results motivate retaining a Python option. A small query language cannot express an arbitrary algorithm or use a scientific library. [Wang et al., Executable Code Actions Elicit Better LLM Agents](https://arxiv.org/abs/2402.01030)

### Existing choices by workload

| Workload | Candidate | Trade-off |
| --- | --- | --- |
| A fixed business action, such as counting unpaid invoices | A named function with typed parameters | The host owns the query. This often removes more opportunities for model error than exposing an entire language. Each new action needs implementation. |
| Predicates, policy checks and routing | CEL or JsonLogic | CEL provides checked expressions over a host-declared environment. JsonLogic serializes a decision as a JSON tree. Table ingestion, identities, budgets and protocol adapters still need a host. [CEL overview](https://cel.dev/overview/cel-overview) · [JsonLogic](https://jsonlogic.com/) |
| Querying nested JSON | JMESPath | Established syntax, functions and cross-language semantics. Choose it when navigating documents dominates the task. RowPlan specializes in rows, strict column errors and bounded streams. [JMESPath specification](https://jmespath.org/specification.html) |
| Small, bounded row transformations | RowPlan | Small deployable interpreter, predictable vocabulary and a schema scoped to one table. Joins, group-by, arbitrary arithmetic, writes and unbounded streaming jobs are outside v1. |
| General Python-subset computations | Pydantic Monty | Existing Python and JS host bindings, code supplied in memory, explicit host capabilities and session limits. Check supported Python features and worker-binary compatibility on the target platform. The included example ran successfully with version 1.7.0. [Monty project](https://github.com/pydantic/monty) · [Resource-limit semantics](https://pydantic.dev/docs/monty/concepts/resource-limits/) |
| Large relational or columnar workloads | DuckDB and Arrow IPC | A bounded backend can accept registered tables and approved query shapes while a columnar engine handles joins, grouping and large batches. Arrow IPC is an appropriate interchange format for batches between processes. A shared pointer is meaningful only inside its owning memory domain. [DuckDB-Wasm](https://github.com/duckdb/duckdb-wasm) · [Arrow IPC](https://arrow.apache.org/docs/python/ipc.html) |
| Compiled, user-extensible kernels | Wasmtime and WASI | Wasm provides a guest memory boundary. The embedder chooses imports and store limits. Compiling, packaging and granting host capabilities remain design work. [Wasmtime security](https://docs.wasmtime.dev/security.html) · [Wasmtime store controls](https://docs.wasmtime.dev/api/wasmtime/struct.Store.html) |

A Lambda execution environment can be reused across invocations. Retaining immutable schemas or an imported interpreter can reduce startup work. Keeping tenant data in module globals or predictable temporary paths couples a later invocation to an earlier one. RowPlan gives every call its own bindings. [AWS execution environment lifecycle](https://docs.aws.amazon.com/lambda/latest/dg/lambda-runtime-environment.html)

## Local small-model experiment

The pilot used the previously installed Gemma 3 1B instruction model, Q4_K_M, with llama.cpp build 9038 on CPU. Temperature was zero, seed 17, context 2,048, generation budget 320 tokens, four threads and one inference slot. Prompts disclosed column names and types. Rows were withheld. Every generated program was evaluated on two fixtures and had to match the independently implemented answer on both. One wrong row, wrong scalar, wrong return shape or evaluation error counted as a failure. Each prompt was sampled once. All inputs were synthetic.

The initial chat endpoint had a grammar-initialization error with this model template. The reported experiment used the native completion endpoint and the same explicit Gemma turn template in both conditions. Runs reused installed weights and required no model download. Constrained runs used llama.cpp's JSON Schema grammar support. [llama.cpp server and grammar parameters](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

| Tasks and interface | Decoder | Raw JSON | Accepted plan or form | Correct on both fixtures |
| --- | --- | ---: | ---: | ---: |
| 8 order questions, pipeline with one worked example | Prompt only | 6/8 | 5/8 | 0/8 |
| Same questions and prompt | Schema | 8/8 | 8/8 | 0/8 |
| Same questions, operation catalog | Prompt only | 0/8 | 0/8 | 0/8 |
| Same questions and catalog | Schema | 8/8 | 0/8 | 0/8 |
| Same questions, fixed-order query form | Prompt only | 0/8 | 0/8 | 0/8 |
| Same questions and form | Schema | 8/8 | 8/8 | **4/8** |
| 6 fresh ticket questions, same query form | Prompt only | 0/6 | 0/6 | 0/6 |
| Same ticket questions and form | Schema | 6/6 | 6/6 | **2/6** |

With the worked example, the model often reproduced a paid-order sum even when asked for a row count. The catalog improved neither answer quality nor step sequencing. The model frequently placed `pluck` before `count`, although pluck finishes a pipeline. The fixed form made these sequences inexpressible. On the order questions it got the count, the total, the paid count and the threshold count right. It omitted a row limit in a projection task and returned a count for a top-two ID request. On the fresh suite it correctly counted red-team tickets and summed total minutes. Those failures illustrate why validation alone cannot determine whether a user asked for a list, total or count.

Raw framing was a separate issue. When the scorer optionally stripped one Markdown JSON fence, prompt-only query forms produced parseable JSON on 8/8 order and 6/6 ticket questions. None became an accepted form. Some answers contained invented records instead of query instructions. The correctness result was unchanged.

**Python control.** The same model generated a Python expression inside a schema-constrained single-string envelope for all 14 questions. A fresh Monty session per fixture received the list of records as `rows`, with a 2 MB guest memory budget and 0.5 s feed limit. Zero of eight order questions and zero of six ticket questions matched both expected answers. Examples included `len(orders)` when only `rows` was bound, and invented bare column variables. The handwritten Monty example returned 25 for the sum of 3² and 4². This distinguishes execution capability from model accuracy.

**Interpretation.** The fixed form is the most promising of the interfaces tested here. Six correct answers across fourteen questions is insufficient evidence for delegating arbitrary user requests to this model unattended. The development questions informed the form design. The six fresh questions were written afterward and used without changing the form. This was one quantized model, one prompt family per interface, two small domains and one deterministic sample per question. Different prompts, fine-tuning, other models or another decoder could change the ranking. The Python control used its own task-appropriate prompt and received no prompt optimization. The results measure first-pass task success under these settings. They do not establish a general hallucination-reduction rate.

## Execution boundary and deployment

- **What a plan controls.** It can select one granted source and transform its rows. There is no eval, import, shell, attribute lookup, clock, random function, filesystem instruction or URL-fetch operation. The Python interpreter implements the operations. A string that resembles code remains data.
- **What is bounded.** The evaluator limits plan size and length, consumed rows, names, JSON nodes, bytes and nesting. For fixed step count, scans visit the bounded input once per applicable stage. Sort can use O(n log n) comparisons and buffers rows. A host iterator, network read, Python allocation, native SDK or the JSON parser still consumes host resources. The deployment sets wall-clock, memory, ingress and concurrency limits. A 1 MiB data budget is not a 1 MiB RSS limit.
- **Where authority lives.** The host grants bindings after access control. A source name has meaning only in that invocation. Keep confidential columns out of the binding. Only trusted configuration can create a file or HTTPS source. An application that lets a model supply that configuration has changed the security boundary. Opaque object handles crossing machines need ownership checks, expiry and byte limits before resolution.
- **Retry semantics.** Pure transformations over an immutable snapshot can be retried. Rebind a new cursor for each attempt. Pin a versioned object or ETag if a retried network read must produce the same data. The current language has no write operation requiring exactly-once delivery.
- **Protocol boundaries.** MCP's tool schema supports discovery and invocations. A2A's Agent Card and message parts support agent interoperability. Schema validity, transport authentication and authority to read a dataset answer three different questions. The MCP integration provides inline and host-bound modes. The shipped A2A agent accepts inline records and returns an immediate message. [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) · [A2A specification](https://a2a-protocol.org/latest/specification/)

## Local verification and deployment evidence

The pure-Python wheel installed offline with pip. Eighteen automated tests passed against the installed wheel with integration dependencies present. They included MCP discovery and calls over stdio, a host-bound MCP query, A2A discovery and JSON-RPC messaging through ASGI, JavaScript Fetch over loopback HTTP, pandas inputs, data limits, short-circuiting and concurrent invocations. A separate live smoke test fetched one public GitHub tags page over verified HTTPS and counted its returned row. The model did not choose the URL.

The test host used Windows, CPython 3.13.1, Node 22.14.0, MCP Python SDK 1.30.0, A2A SDK 1.4.1 and pandas 3.1.2. The DataFrame test also passed with pandas 2.3.3. The wheel targets Python 3.10+ and uses the platform-independent wheel tag. WSL access was denied by the execution environment. Linux execution, a deployed cloud function, cloud cold-start latency, multi-tenant containment and independent security review remain unverified.

A local timing run filtered and summed 1,000 two-field rows. Across 40 warm runs, the median was 11.65 ms and p95 was 13.05 ms. Launching an isolated Python process, importing the library and exiting took a median 1,424.58 ms across 15 launches in this Windows environment. That second measurement includes interpreter and local process-launch overhead. Reusing the executor inside a warm function is directly relevant. Actual deployment cost requires measurements on the target platform.

## Reproduce and extend the evaluation

From the source directory with RowPlan installed, score `evaluation/native-results.json`, `catalog-results.json`, `form-results.json` or `tickets-results.json` using `python evaluation/pilot.py PATH`. Add `--allow-fence` to measure the effect of stripping one complete JSON fence. Score the Python control using `python evaluation/python_baseline.py evaluation/python-results.json` with `pydantic-monty==1.7.0` installed. Raw model answers, oracle code and both sets of fixtures are included. Use `evaluation/timing.py` with the installed wheel to repeat the local timing measurement.

To repeat inference with an already available compatible Gemma 3 1B GGUF, start llama.cpp with model alias `gemma3-1b`, one slot, a 2,048-token context, four CPU threads and GPU offload disabled. Give the pilot a new output filename plus `--url http://127.0.0.1:8080/completion`. Choose the default worked-example prompt, `--catalog`, `--form` or `--form --tickets`. The Python control takes the same endpoint. The recorded model blob began with SHA-256 `7cd4618c1faf8b72`.

For a deployment decision, build a held-out set from the application's own work, including requests the language cannot express. Keep an explicit route for clarification or a different executor before forcing a query schema. Compare a named tool, the fixed form and sandboxed Python on the same requests. Record invalid syntax, invalid field, invalid sequence, wrong answer, unsupported request handled correctly, repair success, latency and tokens separately. Grade against hidden fixtures with nulls, ties, empty input and tenant-specific columns. An application with a known output contract can reject a scalar where a list was requested. Only a semantic check using independent information can catch a well-formed answer to the wrong question.
