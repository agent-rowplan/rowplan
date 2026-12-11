---
title: Bind DataFrames, JSON files and streams
description: Pass lists, pandas DataFrames, CSV, nested JSON, NDJSON streams and configured HTTPS sources to RowPlan. Learn when data is buffered or consumed on demand.
---
# Bind in-memory data, files and streams

A source name refers to a value supplied by the host for the current call. Separate agents can use the same name for different datasets. Give each reader its own cursor and authorize its rows and columns before binding them.

| Input | Host API | Behavior |
| --- | --- | --- |
| Python records | `run(plan, {"orders": rows})` | Bind a list directly. |
| Iterator | `Table(iterator, fields)` | Declared fields enable validation before reading a row, including for an empty table. |
| pandas | `dataframe_rows(frame)` | Iterates records, omits the index and converts pandas missing values to null. Dates use ISO text. |
| CSV | `csv_rows(binary_file)` | Reads a header and supports quoted newlines. Cells remain strings until the host converts them. |
| JSON | `json_rows(binary_file, path=("payload", "items"))` | Reads a bounded document and selects its configured row array. |
| NDJSON | `ndjson_rows(binary_file, fields=["amount"])` | Reads one JSON record per line on demand. |
| HTTPS JSON | `https_json_rows(configured_url, path=...)` | Uses a host-configured HTTPS endpoint, a byte budget and a socket timeout. Redirects are disabled. |

The adapter functions are in `rowplan.inputs`. Install the `pandas` extra to use DataFrames. Convert application-specific cell types to JSON explicitly.

## Sum a column from a byte stream

```python
from io import BytesIO
from rowplan import run
from rowplan.inputs import ndjson_rows

plan = {"source": "events", "steps": [{"op": "sum", "field": "amount"}]}
with BytesIO(b'{"amount":5}\n{"amount":8}\n') as stream:
    rows = ndjson_rows(stream, fields=["amount"])
    assert run(plan, {"events": rows}) == 13
```

Filter, project, take, count and sum can process rows incrementally. Sort buffers the rows reaching that stage. Returning rows or a column materializes the result. For retries, create a fresh cursor over the same version of the input. [Budgets and serverless deployment](execution-limits.md)
