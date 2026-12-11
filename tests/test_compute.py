import asyncio
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
import json
import subprocess
import sys
import unittest

from rowplan import PlanError
from rowplan.api import compute_lambda_handler, lambda_handler
from rowplan.compute import compute, compute_pool, execute_compute


@unittest.skipUnless(find_spec("pydantic_monty"), "compute extra absent")
class ComputeTests(unittest.TestCase):
    def test_text_and_nested_data(self):
        self.assertEqual(compute("sorted(set(data.lower().split()))", "Blue red blue"), ["blue", "red"])
        data = {"menu": {"sections": [{"name": "Tea", "visible": True}, {"name": "Juice", "visible": False}]}}
        self.assertEqual(compute("[s['name'] for s in data['menu']['sections'] if s['visible']]", data), ["Tea"])

    def test_dependency_order(self):
        code = """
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
        self.assertEqual(compute(code, {"ship": ["test"], "test": ["build"], "build": []}), ["build", "test", "ship"])
        with self.assertRaisesRegex(PlanError, "cycle"):
            compute(code, {"a": ["b"], "b": ["a"]})

    def test_fresh_sessions_and_concurrent_inputs(self):
        with compute_pool() as pool:
            self.assertEqual(compute("private_value = 17\nprivate_value", pool=pool), 17)
            with self.assertRaisesRegex(PlanError, "private_value"):
                compute("private_value", pool=pool)
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(compute, "data * 2", n, pool=pool) for n in range(8)]
                self.assertEqual([f.result() for f in futures], list(range(0, 16, 2)))

    def test_limits_and_error_contract(self):
        with compute_pool() as pool:
            cases = [("def broken(", None, "syntax"), ("1 / 0", None, "runtime"),
                     ("{1, 2}", None, "type"), ("1", {"key": object()}, "type"),
                     ("len(data)", "x" * (1024 * 1024 + 1), "limit"),
                     ("'s' * 1048577", None, "limit"), ("'x' * 9000000", None, "limit"),
                     ("while True:\n    pass", None, "limit")]
            for code, data, expected in cases:
                with self.subTest(code=code):
                    with self.assertRaises(PlanError) as raised:
                        compute(code, data, pool=pool)
                    self.assertEqual(raised.exception.code, expected)
            self.assertEqual(compute("2 ** 4", pool=pool), 16)
        self.assertFalse(execute_compute({"code": "1", "data": None, "extra": True})["ok"])

    def test_cli_print_and_http_dispatch(self):
        req = {"code": "print('progress')\ndata[::-1]", "data": "abc"}
        completed = subprocess.run([sys.executable, "-m", "rowplan", "compute"], input=json.dumps(req),
                                   capture_output=True, text=True, timeout=20, check=True)
        self.assertEqual(json.loads(completed.stdout), {"ok": True, "value": "cba"})
        event = {"requestContext": {"http": {"method": "POST"}}, "body": json.dumps(req)}
        self.assertEqual(lambda_handler(event, None)["statusCode"], 400)
        reply = compute_lambda_handler(event, None)
        self.assertEqual(json.loads(reply["body"]), {"ok": True, "value": "cba"})

    @unittest.skipUnless(find_spec("mcp"), "mcp extra absent")
    def test_mcp_compute_tool(self):
        from mcp.shared.memory import create_connected_server_and_client_session
        from rowplan.mcp_server import make_compute_server

        async def exchange():
            async with create_connected_server_and_client_session(make_compute_server()) as session:
                tools = await session.list_tools()
                self.assertEqual([t.name for t in tools.tools], ["compute_python"])
                reply = await session.call_tool("compute_python", {"code": "data.title()", "data": "hello world"})
                self.assertEqual(reply.structuredContent["value"], "Hello World")
        asyncio.run(exchange())

    @unittest.skipUnless(find_spec("a2a"), "a2a extra absent")
    def test_a2a_compute_agent(self):
        import httpx
        from rowplan.a2a_server import make_app

        async def exchange():
            app = make_app("https://test.invalid", compute=True)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
                card = (await client.get("/.well-known/agent-card.json")).json()
                self.assertEqual(card["skills"][0]["id"], "compute_python")
                payload = {"jsonrpc": "2.0", "method": "SendMessage", "id": 1, "params": {"message": {
                    "messageId": "compute-1", "role": "ROLE_USER", "parts": [{"mediaType": "application/json",
                    "data": {"code": "sorted(data)", "data": ["b", "a"]}}]}}}
                reply = (await client.post("/rpc", headers={"A2A-Version": "1.0"}, json=payload)).json()
                self.assertEqual(reply["result"]["message"]["parts"][0]["data"], {"ok": True, "value": ["a", "b"]})
        asyncio.run(exchange())
