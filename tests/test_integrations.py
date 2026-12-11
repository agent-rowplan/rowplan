import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.util import find_spec
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import unittest

from rowplan.api import compute_lambda_handler, lambda_handler

REQUEST = {"plan": {"source": "r", "steps": [{"op": "take", "n": 1}, {"op": "pluck", "field": "x"}]},
           "inputs": {"r": [{"x": 42}, {"x": 9}]}}


class ProtocolTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("mcp"), "mcp extra absent")
    def test_bound_mcp_table(self):
        from mcp.shared.memory import create_connected_server_and_client_session
        from rowplan.mcp_server import make_table_server

        async def exchange():
            calls = []
            def open_rows():
                calls.append(1)
                return [{"amount": len(calls)}]
            server = make_table_server("private_orders", {"amount": "number"}, open_rows)
            async with create_connected_server_and_client_session(server) as session:
                tools = await session.list_tools()
                self.assertEqual([t.name for t in tools.tools], ["query_rows"])
                valid = {"answer": {"kind": "sum", "field": "amount"}}
                for expected in (1, 2):
                    reply = await session.call_tool("query_rows", valid)
                    self.assertEqual(reply.structuredContent["value"], expected)
                invalid = await session.call_tool("query_rows", {"answer": {"kind": "sum", "field": "secret"}})
                self.assertTrue(invalid.isError)
                self.assertEqual(len(calls), 2)
        asyncio.run(exchange())

    @unittest.skipUnless(find_spec("a2a"), "a2a extra absent")
    def test_a2a_discovery_and_message(self):
        import httpx
        from rowplan.a2a_server import make_app

        async def exchange():
            app = make_app("https://test.invalid")
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test.invalid") as client:
                card = (await client.get("/.well-known/agent-card.json")).json()
                self.assertEqual(card["supportedInterfaces"][0]["protocolVersion"], "1.0")
                payload = {"jsonrpc": "2.0", "method": "SendMessage", "id": 1, "params": {"message": {
                    "messageId": "test-1", "role": "ROLE_USER", "parts": [{"data": REQUEST, "mediaType": "application/json"}]}}}
                response = (await client.post("/rpc", headers={"A2A-Version": "1.0"}, json=payload)).json()
                self.assertIn("result", response, response)
                reply = response["result"]["message"]
                self.assertEqual(reply["parts"][0]["data"], {"ok": True, "value": [42]})
                self.assertEqual(reply["role"], "ROLE_AGENT")
        asyncio.run(exchange())

    @unittest.skipUnless(find_spec("mcp"), "mcp extra absent")
    def test_mcp_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        import os

        async def exchange():
            env = {k: os.environ[k] for k in ("PYTHONPATH", "PYTHONDONTWRITEBYTECODE") if k in os.environ}
            params = StdioServerParameters(command=sys.executable, args=["-m", "rowplan", "mcp"], env=env)
            async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
                await session.initialize()
                tools = await session.list_tools()
                self.assertEqual([t.name for t in tools.tools], ["rowplan_v1"])
                good = await session.call_tool("rowplan_v1", REQUEST)
                self.assertEqual(good.structuredContent, {"ok": True, "value": [42]})
                bad = await session.call_tool("rowplan_v1", {**REQUEST, "plan": {"source": "missing", "steps": []}})
                self.assertTrue(bad.isError)
                self.assertEqual(bad.structuredContent["error"]["code"], "source")
        asyncio.run(exchange())

    @unittest.skipUnless(shutil.which("node"), "Node absent")
    def test_js_client_over_http(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"])).decode()
                handler = compute_lambda_handler if self.path == "/compute" else lambda_handler
                response = handler({"requestContext": {"http": {"method": "POST"}}, "body": body}, None)
                self.send_response(response["statusCode"])
                self.end_headers()
                self.wfile.write(response["body"].encode())

            def log_message(self, format, *args):
                pass

        module = (Path(__file__).resolve().parents[1] / "js" / "client.mjs").as_uri()
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}"
                script = f"""
                import {{runRowPlan, runCompute}} from {json.dumps(module)};
                const endpoint = {json.dumps(endpoint)};
                const {{plan, inputs}} = {json.dumps(REQUEST)};
                const result = await runRowPlan(endpoint, plan, inputs);
                if (JSON.stringify(result) !== '[42]') throw Error('Wrong answer');
                if ({json.dumps(find_spec("pydantic_monty") is not None)}) {{
                    const text = await runCompute(endpoint + '/compute', 'data.upper()', 'hello');
                    if (text !== 'HELLO') throw Error('Wrong compute result');
                }}
                try {{ await runRowPlan(endpoint, {{source:'missing', steps:[]}}, inputs); }}
                catch (err) {{ if (err.code === 'source') process.exit(0); throw err; }}
                process.exit(1);
                """
                subprocess.run(["node", "--input-type=module", "-e", script], check=True, timeout=20)
            finally:
                server.shutdown()
                thread.join()
