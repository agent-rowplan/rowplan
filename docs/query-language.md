---
title: JSON query forms and pipeline operations
description: Reference the RowPlan query form, comparison operators, projection, sorting and terminal operations. Validate an agent plan and interpret structured errors.
---
# JSON query language reference

A query form has a required `answer` and optional `filters`, `sort` and `limit`. Filters must all match. The engine applies them before sorting and limiting rows, then computes the answer. Use `count` for a count, `sum` for a numeric total, `values` for a list of values, `columns` for projected records and `rows` for full records.

For “give me the two highest-scoring names,” the form is:

```json
{"sort":{"field":"score","order":"desc"},"limit":2,"answer":{"kind":"values","field":"name"}}
```

## Ordered pipelines

Use a pipeline when step order matters, such as taking the first ten rows before sorting. A v1 plan contains a `source` name and an array of `steps`. An empty array returns the bound rows. Each step has an `op` key.

| Operation | Arguments | Effect |
| --- | --- | --- |
| `where` | `field`, `cmp`, `value` | Filter rows using `eq`, `ne`, `gt`, `gte`, `lt` or `lte`. |
| `select` | `fields` | Keep the named columns in order. |
| `sort` | `field`, `order` | Stable numeric or text sort using `asc` or `desc`. |
| `take` | `n` | Consume up to this many rows from the preceding stage. |
| `count` | none | Finish with the row count. |
| `sum` | `field` | Finish with the sum of a numeric column. |
| `pluck` | `field` | Finish with a list of values from one column. |

## Validate a plan before reading data

```python
from rowplan import PlanError, validate

plan = {"source": "orders", "steps": [{"op": "sum", "field": "price"}]}
try:
    validate(plan, fields=["amount"])
except PlanError as error:
    assert error.as_dict()["code"] == "field"
    assert error.as_dict()["path"] == "$.steps[0].field"
```

The error includes a code, path and message. Validation checks names and sequence. Actual row shapes and value types are checked during consumption. A syntactically valid count can still answer the wrong question when the user asked for a list. Check the expected return shape when your application knows it.

## Value semantics

Rows share one set of nonempty string keys. Nested JSON cells pass through `select` and `pluck`. Ordered comparisons accept compatible numbers or strings. Booleans are distinct from numbers. Sum requires numeric values in every consumed row and returns zero on empty input. Two equal sort keys retain their original order. [Data types and source bindings](data-sources.md)
