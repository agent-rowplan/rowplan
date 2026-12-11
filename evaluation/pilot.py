"""Paired local model pilot. Generate with a running llama.cpp server, then score offline."""
import argparse
import json
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

from rowplan.language import plan_schema

FIELDS = ["id", "region", "amount", "paid"]
TASKS = [
    ("How many orders are there?", lambda rows: len(rows)),
    ("What is the sum of amount for all orders?", lambda rows: sum(r["amount"] for r in rows)),
    ("How many orders have paid equal to true?", lambda rows: sum(r["paid"] for r in rows)),
    ("List the id values for orders in region 'east', in their original order.", lambda rows: [r["id"] for r in rows if r["region"] == "east"]),
    ("Return only the id and amount columns for the first two orders, as rows.", lambda rows: [{k: r[k] for k in ("id", "amount")} for r in rows[:2]]),
    ("Return a list of id values for the two orders with the highest amount, largest first.", lambda rows: [r["id"] for r in sorted(rows, key=lambda r: -r["amount"])[:2]]),
    ("What is the sum of amount for unpaid orders in region 'west'?", lambda rows: sum(r["amount"] for r in rows if not r["paid"] and r["region"] == "west")),
    ("How many orders have amount greater than or equal to 10?", lambda rows: sum(r["amount"] >= 10 for r in rows)),
]
FIXTURES = [
    [("A", "east", 10, True), ("B", "west", 25, False), ("C", "west", 8, True), ("D", "east", 32, False)],
    [("V", "west", 5, False), ("W", "east", 14, False), ("X", "west", 10, False), ("Y", "east", 4, True), ("Z", "west", 20, True)],
]
RULES = """Write one RowPlan v1 JSON object with source and steps. No prose.
Only source: orders. Columns: id (text), region (text), amount (number), paid (boolean).
Steps run left to right. where(field,cmp,value) keeps matching rows. cmp: eq, ne, gt, gte, lt, lte.
select(fields) keeps columns as rows. sort(field,order) uses asc or desc. take(n) keeps the first n rows.
End with count() for a row count, sum(field) for a total, pluck(field) for a list of values.
Omit a terminal operation to return rows. Every step uses an "op" key and named arguments.
Example for total paid amount: {"source":"orders","steps":[{"op":"where","field":"paid","cmp":"eq","value":true},{"op":"sum","field":"amount"}]}"""

TICKET_FIELDS = ["ticket", "team", "minutes", "closed"]
TICKET_TASKS = [
    ("Count the tickets assigned to the team 'red'.", lambda rows: sum(r["team"] == "red" for r in rows)),
    ("List all ticket values in their current order.", lambda rows: [r["ticket"] for r in rows]),
    ("Give the total minutes across all tickets.", lambda rows: sum(r["minutes"] for r in rows)),
    ("Return the first three tickets as full records.", lambda rows: rows[:3]),
    ("How many closed tickets took less than 15 minutes?", lambda rows: sum(r["closed"] and r["minutes"] < 15 for r in rows)),
    ("List the ticket values for the two shortest tickets, shortest first.", lambda rows: [r["ticket"] for r in sorted(rows, key=lambda r: r["minutes"])[:2]]),
]
TICKET_FIXTURES = [
    [("a", "red", 15, True), ("b", "blue", 6, True), ("c", "red", 8, False), ("d", "red", 21, False)],
    [("m", "blue", 4, False), ("n", "blue", 18, True), ("o", "red", 3, True), ("p", "blue", 11, True), ("q", "red", 15, False)],
]


def generate(url, model, output, catalog, form, tickets):
    records = []
    suite = TICKET_TASKS if tickets else TASKS
    fields = TICKET_FIELDS if tickets else FIELDS
    for i, (task, _) in enumerate(suite):
        modes = ("prompt", "schema") if i % 2 == 0 else ("schema", "prompt")
        for mode in modes:
            from rowplan.prompt import agent_prompt
            from rowplan.query import query_prompt, query_schema
            columns = dict(zip(fields, ("text", "text", "number", "boolean")))
            content = agent_prompt(task, "orders", columns) if catalog else RULES + "\nTask: " + task
            if form:
                content = query_prompt(task, columns)
            prompt = "<start_of_turn>user\n" + content + "<end_of_turn>\n<start_of_turn>model\n"
            body = {"model": model, "prompt": prompt, "temperature": 0, "seed": 17,
                    "n_predict": 320, "stop": ["<end_of_turn>"], "stream": False}
            if mode == "schema":
                body["json_schema"] = query_schema(columns) if form else plan_schema(["orders"], FIELDS)
            start = time.monotonic()
            req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=150) as resp:
                result = json.load(resp)
            records.append({"task": i + 1, "suite": "tickets" if tickets else "orders", "mode": mode, "prompt_style": "form" if form else "catalog" if catalog else "example", "text": result["content"],
                            "elapsed_s": round(time.monotonic() - start, 3)})
            output.write_text(json.dumps(records, indent=2), encoding="utf-8")
            print(i + 1, mode, flush=True)


def score(records, allow_fence=False):
    from rowplan import PlanError, run, validate
    summary = {}
    for record in records:
        tickets = record.get("suite") == "tickets"
        fields, suite, fixtures, source = (TICKET_FIELDS, TICKET_TASKS, TICKET_FIXTURES, "tickets") if tickets else (FIELDS, TASKS, FIXTURES, "orders")
        entry = summary.setdefault(record["mode"], {"total": 0, "json": 0, "accepted": 0, "correct": 0})
        entry["total"] += 1
        try:
            answer = record["text"].strip()
            if allow_fence:
                match = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", answer, re.DOTALL | re.IGNORECASE)
                if match:
                    answer = match.group(1)
            plan = json.loads(answer)
        except ValueError:
            continue
        entry["json"] += 1
        try:
            if record.get("prompt_style") == "form":
                from rowplan.query import compile_query
                plan = compile_query(plan, source, fields)
            validate(plan, fields)
            if plan["source"] != source:
                continue
            entry["accepted"] += 1
            oracle = suite[record["task"] - 1][1]
            for fixture in fixtures:
                rows = [dict(zip(fields, row)) for row in fixture]
                actual = run(plan, {source: rows})
                if json.dumps(actual, sort_keys=True) != json.dumps(oracle(rows), sort_keys=True):
                    break
            else:
                entry["correct"] += 1
        except PlanError:
            pass
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--url", help="Local llama.cpp /completion endpoint. Omit to score saved answers.")
    parser.add_argument("--model", default="gemma3-1b")
    parser.add_argument("--allow-fence", action="store_true", help="Also accept one complete Markdown JSON fence when scoring.")
    parser.add_argument("--catalog", action="store_true", help="Use the catalog prompt instead of the worked example.")
    parser.add_argument("--form", action="store_true", help="Use the fixed-order query form.")
    parser.add_argument("--tickets", action="store_true", help="Fresh tasks and fixtures for the fixed-order form.")
    args = parser.parse_args()
    if args.url:
        if args.tickets and not args.form:
            parser.error("--tickets requires --form")
        generate(args.url, args.model, args.output, args.catalog, args.form, args.tickets)
    else:
        print(json.dumps(score(json.loads(args.output.read_text(encoding="utf-8")), args.allow_fence), indent=2))
