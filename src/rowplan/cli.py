import argparse
import asyncio
import json
import sys

from .api import execute_bytes
from .language import plan_schema
from .values import MAX_WIRE, encode


def main():
    parser = argparse.ArgumentParser(prog="rowplan")
    parser.add_argument("command", choices=("run", "schema", "mcp", "compute", "mcp-compute"))
    args = parser.parse_args()
    if args.command == "schema":
        print(json.dumps(plan_schema(), indent=2))
        return 0
    if args.command in ("mcp", "mcp-compute"):
        from .mcp_server import serve
        asyncio.run(serve(compute=args.command == "mcp-compute"))
        return 0
    raw = sys.stdin.buffer.read(MAX_WIRE + 1)
    if args.command == "compute":
        from .compute import execute_compute
        result = execute_bytes(raw, executor=execute_compute)
    else:
        result = execute_bytes(raw)
    sys.stdout.buffer.write(encode(result) + b"\n")
    return 0 if result["ok"] else 1
