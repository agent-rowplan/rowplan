---
title: Install RowPlan and run your first agent query
description: Install agent-rowplan, bind Python records to a named source and run a validated JSON query. Try the same computation from stdin without creating a script.
---
# Install RowPlan and run your first query

The distribution name is `agent-rowplan` and the Python import is `rowplan`. To install from a source checkout, use `python -m pip install .`. For the published 0.2.0 release, use the package index command below.

```sh
python -m pip install agent-rowplan==0.2.0
```

## Find the total for one region

Give the model the column names and types. Keep the records in your application. In this example the proposed query asks for a sum over the west region.

```python
from rowplan import run
from rowplan.query import compile_query

orders = [{"region": "west", "amount": 12}, {"region": "east", "amount": 7}]
columns = {"region": "text", "amount": "number"}
query = {
    "filters": [{"field": "region", "cmp": "eq", "value": "west"}],
    "answer": {"kind": "sum", "field": "amount"},
}
plan = compile_query(query, source="orders", fields=columns)
assert run(plan, {"orders": orders}) == 12
```

`compile_query` checks the query and translates it to an ordered pipeline. `run` resolves the source name against this invocation's bindings. To invoke a constrained decoder, supply `query_schema(columns)` as its output schema and `query_prompt(question, columns)` as its prompt. Both functions are in `rowplan.query`.

## Run the CLI from PowerShell

```powershell
'{"plan":{"source":"orders","steps":[{"op":"count"}]},"inputs":{"orders":[{"amount":12}]}}' | python -m rowplan run
```

The command writes `{"ok":true,"value":1}`. To inspect the pipeline schema, run `python -m rowplan schema`.

Use the [query reference](query-language.md) for filters and projections, or [install compute](python-compute.md) to run loops and functions on JSON input.
