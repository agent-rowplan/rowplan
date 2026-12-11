"""Compare a familiar expression language with the form, using the same local model and fixtures."""
import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen

from pilot import FIELDS, FIXTURES, TASKS, TICKET_FIELDS, TICKET_FIXTURES, TICKET_TASKS


def generate(url, path):
    records = []
    for name, fields, tasks in [("orders", FIELDS, TASKS), ("tickets", TICKET_FIELDS, TICKET_TASKS)]:
        columns = dict(zip(fields, ("str", "str", "number", "bool")))
        for i, (task, _) in enumerate(tasks):
            content = ("Translate the request into a single Python expression. The variable rows contains a list of dictionaries. "
                       "Column names and Python types: " + json.dumps(columns) +
                       ". Return an object with one string field named expression. You may use Python built-ins and comprehensions. "
                       "No imports, printing, or file access.\nRequest: " + task)
            body = {"model": "gemma3-1b", "temperature": 0, "n_predict": 320, "seed": 17,
                    "prompt": "<start_of_turn>user\n" + content + "<end_of_turn>\n<start_of_turn>model\n",
                    "stop": ["<end_of_turn>"], "stream": False, "json_schema": {
                        "type": "object", "properties": {"expression": {"type": "string", "maxLength": 800}},
                        "required": ["expression"], "additionalProperties": False}}
            req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=150) as response:
                text = json.load(response)["content"]
            records.append({"suite": name, "task": i + 1, "text": text})
            path.write_text(json.dumps(records, indent=2), encoding="utf-8")
            print(name, i + 1, flush=True)


def score(records):
    from pydantic_monty import Monty, MontyRuntimeError, MontySyntaxError
    limits = {"max_memory": 2_000_000, "max_feed_duration_secs": 0.5, "max_recursion_depth": 40}
    summary = {}
    with Monty() as pool:
        for rec in records:
            fields, suite, fixtures = (FIELDS, TASKS, FIXTURES) if rec["suite"] == "orders" else (TICKET_FIELDS, TICKET_TASKS, TICKET_FIXTURES)
            entry = summary.setdefault(rec["suite"], {"total": 0, "executed_both": 0, "correct": 0})
            entry["total"] += 1
            try:
                program = json.loads(rec["text"])["expression"]
                matches = []
                for fixture in fixtures:
                    rows = [dict(zip(fields, values)) for values in fixture]
                    with pool.checkout(limits=limits) as session:
                        value = session.feed_run(program, inputs={"rows": rows})
                    expected = suite[rec["task"] - 1][1](rows)
                    matches.append(json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True))
                entry["executed_both"] += 1
                entry["correct"] += int(all(matches))
            except (MontyRuntimeError, MontySyntaxError, TypeError, ValueError, KeyError) as exc:
                print(rec["suite"], rec["task"], type(exc).__name__)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--url")
    args = parser.parse_args()
    if args.url:
        generate(args.url, args.output)
    else:
        print(json.dumps(score(json.loads(args.output.read_text(encoding="utf-8"))), indent=2))
