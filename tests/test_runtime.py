import base64
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from itertools import repeat
import json
import unittest

from rowplan import PlanError, Table, plan_schema, run, validate
from rowplan.api import execute_bytes, lambda_handler
from rowplan.inputs import csv_rows, dataframe_rows, json_rows, ndjson_rows, https_json_rows
from rowplan.query import compile_query
from rowplan.values import MAX_BYTES, MAX_WIRE


def plan(*steps):
    return {"source": "r", "steps": list(steps)}


def evaluate(rows, *steps):
    return run(plan(*steps), {"r": rows})


class RuntimeTests(unittest.TestCase):
    def test_composition_and_projection(self):
        rows = [{"a": 1, "x": "k"}, {"a": 3, "x": "m"}, {"a": 3, "x": "n"}]
        self.assertEqual(evaluate(rows, {"op": "where", "field": "a", "cmp": "gte", "value": 2},
                                  {"op": "sort", "field": "a", "order": "desc"}, {"op": "take", "n": 2},
                                  {"op": "select", "fields": ["x"]}, {"op": "pluck", "field": "x"}), ["m", "n"])

    def test_unknown_source_or_op(self):
        for p in (plan({"op": "other"}), {"source": "another", "steps": []}):
            with self.assertRaises(PlanError):
                run(p, {"r": []})

    def test_sequence_and_schema_fail_before_consumption(self):
        def fail():
            raise AssertionError("Read input before validation")
            yield
        for steps in ([{"op": "count"}, {"op": "take", "n": 1}],
                      [{"op": "select", "fields": ["y"]}],
                      [{"op": "select", "fields": ["x"]}, {"op": "pluck", "field": "y"}]):
            with self.assertRaises(PlanError):
                evaluate(Table(fail(), ("x",)), *steps)

    def test_numeric_and_null_rules(self):
        rows = [{"x": True}, {"x": 1}, {"x": None}]
        self.assertEqual(evaluate(rows, {"op": "where", "cmp": "eq", "value": 1, "field": "x"}, {"op": "count"}), 1)
        for step in ({"op": "sum", "field": "x"}, {"op": "sort", "field": "x", "order": "asc"},
                     {"op": "where", "cmp": "gt", "value": 0, "field": "x"}):
            with self.assertRaises(PlanError):
                evaluate(rows, step)
        self.assertEqual(evaluate([], {"op": "sum", "field": "x"}), 0)
        for value in (float("inf"), 1 << 53, object()):
            with self.assertRaises(PlanError):
                evaluate([{"x": value}])

    def test_values_are_detached(self):
        rows = [{"x": [[1]]}]
        result = evaluate(rows)
        result[0]["x"][0].append(2)
        self.assertEqual(rows, [{"x": [[1]]}])

    def test_parallel_requests(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            values = list(pool.map(lambda x: evaluate([{"n": x}], {"op": "sum", "field": "n"}), range(128)))
        self.assertEqual(values, list(range(128)))

    def test_row_stream_stops(self):
        seen = []
        def values():
            for i in range(100):
                seen.append(i)
                yield {"x": i}
        self.assertEqual(evaluate(Table(values(), ("x",)), {"op": "take", "n": 2}), [{"x": 0}, {"x": 1}])
        self.assertEqual(seen, [0, 1])

    def test_limits(self):
        for rows in (Table(repeat({"x": 1}, 10001)), [{"x": "A" * MAX_BYTES}], [{"x": [0] * 100_000}]):
            with self.assertRaisesRegex(PlanError, "limit"):
                evaluate(rows, {"op": "count"})
        for p in (plan(*[{"op": "take", "n": 2}] * 13), plan({"op": "take", "n": True}),
                  plan({"op": "take", "n": -1}), plan({"op": "select", "fields": ["x", "x"]})):
            with self.assertRaises(PlanError):
                validate(p)

    def test_malformed_inputs(self):
        for raw in (b'{"plan":1,"plan":2}', b"[" * 400, b"\xff", b" " * (MAX_WIRE + 1), b"NaN", b"[]"):
            self.assertFalse(execute_bytes(raw)["ok"])
        for rows in ([{"x": 1}, {"y": 1}], [[1]], [{"": 1}]):
            with self.assertRaises(PlanError):
                evaluate(rows)

    def test_csv_and_json_files(self):
        data = csv_rows(BytesIO(b'id,title\r\n1,"x\r\ny"\r\n'))
        self.assertEqual(evaluate(data), [{"id": "1", "title": "x\r\ny"}])
        with self.assertRaises(PlanError):
            csv_rows(BytesIO(b"id,id\n1,1"))
        with self.assertRaises(PlanError):
            evaluate(csv_rows(BytesIO(b"a,b\n1\n")))
        self.assertEqual(evaluate(json_rows(BytesIO(b'{"data":[{"x":4}]}'), ("data",))), [{"x": 4}])
        self.assertEqual(evaluate(ndjson_rows(BytesIO(b'{"x":4}\n\n{"x":3}\n')), {"op": "sum", "field": "x"}), 7)

    def test_remote_configuration(self):
        for url in ("file:///data", "http://example.org", "https://user@example.org"):
            with self.assertRaises(PlanError):
                https_json_rows(url)

    def test_dataframe(self):
        try:
            import pandas as pd
        except ImportError:
            self.skipTest("pandas extra absent")
        df = pd.DataFrame({"x": pd.Series([3, None], dtype="Int64"),
                           "date": [pd.Timestamp("2020-01-01"), pd.NaT]})
        self.assertEqual(evaluate(dataframe_rows(df)), [{"x": 3, "date": "2020-01-01T00:00:00"}, {"x": None, "date": None}])

    def test_lambda_and_schema(self):
        raw = json.dumps({"plan": plan({"op": "count"}), "inputs": {"r": [{"a": 4}]}}).encode()
        event = {"requestContext": {"http": {"method": "POST"}}, "body": base64.b64encode(raw).decode(), "isBase64Encoded": True}
        reply = lambda_handler(event, None)
        self.assertEqual(json.loads(reply["body"]), {"ok": True, "value": 1})
        self.assertEqual(lambda_handler({**event, "body": "*"}, None)["statusCode"], 400)
        self.assertEqual(lambda_handler({}, None)["statusCode"], 405)
        self.assertEqual(plan_schema(["r"])["properties"]["source"]["enum"], ["r"])

    def test_query_form(self):
        query = {"filters": [{"field": "x", "cmp": "lt", "value": 3}], "sort": {"field": "x", "order": "desc"},
                 "limit": 1, "answer": {"kind": "values", "field": "x"}}
        p = compile_query(query, "r", ["x"])
        self.assertEqual(run(p, {"r": [{"x": 1}, {"x": 2}, {"x": 3}]}), [2])
        with self.assertRaises(PlanError):
            compile_query({"answer": {"kind": "sum"}}, "r")
