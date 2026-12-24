"""Exercise the local bridge against a real Studio with simulated Blender jobs."""

import asyncio
import importlib.util
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.agents.contract import ROOT
from planfilm.mcp import Studio
from planfilm.studio.server import make_server


class BridgeTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=Path("fake")))
        self.render = self.enterContext(patch("planfilm.studio.server.render_tour"))
        server = self.enterContext(make_server(folder, 0))
        self.ws = server.workspace
        self.rev = self.ws.state()["revision"]
        self.bridge = Studio(server.server_port)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def test_only_local_ports_and_unquoted_sha256_revisions(self):
        for port in (True, 0, 65536, "8848", "localhost"):
            with self.subTest(port=port), self.assertRaises(ValueError):
                Studio(port)
        with patch("planfilm.mcp.HTTPConnection") as connect:
            for rev in (None, "", "*", "f" * 63, '"' + self.rev + '"', self.rev + "\r\n"):
                with self.subTest(rev=rev), self.assertRaisesRegex(ValueError, "sürümü"):
                    self.bridge.render(rev, "walk", 0, "interior", "draft")
            connect.assert_not_called()
            connect.return_value.request.side_effect = ConnectionRefusedError
            with self.assertRaisesRegex(ValueError, "Studio'ya ulaşılamadı"):
                self.bridge.state()
            connect.assert_called_once_with("127.0.0.1", self.bridge.port, timeout=20)
            connect.return_value.close.assert_called_once()

    def test_http_errors_no_redirect_and_no_retry(self):
        with patch("planfilm.mcp.HTTPConnection") as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 302
            response.read.return_value = b""
            with self.assertRaisesRegex(ValueError, "HTTP 302"):
                self.bridge.render(self.rev, "walk", 0, "interior", "draft")
            conn.request.assert_called_once()
            self.assertEqual(conn.request.call_args.args[:2], ("POST", "/api/agent/render"))
            self.assertEqual(conn.request.call_args.args[3]["If-Match"], f'"{self.rev}"')
            response.status = 200
            response.read.return_value = b"{}"
            with self.assertRaisesRegex(ValueError, "Beklenmeyen"):
                self.bridge.state()

    def test_studio_controls_access_and_saves_only_after_review(self):
        with self.assertRaisesRegex(ValueError, "403.*erişimi"):
            self.bridge.state(include_plan=True)
        self.ws.control("enable", self.rev)
        self.assertNotIn("plan", self.bridge.state())
        self.assertNotIn("source", self.bridge.state(include_plan=True))
        with self.assertRaisesRegex(ValueError, "412.*sürümü"):
            self.bridge.propose_route("f" * 64, 4, [[7.95, 6.45]], [])
        before = self.bridge.state(include_plan=True)["plan"]
        result = self.bridge.propose_route(self.rev, 10, [[10.3, 6.7]], [dict(wall=2, offset=1.7)])
        self.assertEqual(set(result), {"frames", "events", "parent"})
        self.assertEqual(result["parent"], self.rev)
        self.assertEqual(before, self.bridge.state(include_plan=True)["plan"])
        self.assertTrue(self.bridge.state()["pending"])
        self.ws.control("disable", self.rev)
        with self.assertRaisesRegex(ValueError, "403"):
            self.bridge.render(self.rev, "walk", 0, "interior", "draft")
        self.render.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "Install requirements-mcp.txt for stdio")
    def test_stdio_sdk_route_review_and_single_render(self):
        # Start a real SDK subprocess. The bridge only knows the Studio port.
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def run():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-B", "-m", "planfilm.mcp", "--port", str(self.bridge.port)],
                cwd=str(ROOT),
            )
            async with stdio_client(params) as streams, ClientSession(*streams) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual(
                    {tool.name for tool in tools},
                    {
                        "planfilm_get_plan",
                        "planfilm_propose_route",
                        "planfilm_render",
                        "planfilm_status",
                    },
                )
                disabled = await session.call_tool("planfilm_get_plan", {})
                self.assertTrue(disabled.isError)
                self.assertIn("erişimi", disabled.content[0].text)
                self.ws.control("enable", self.rev)
                state = await session.call_tool("planfilm_get_plan", {})
                self.assertEqual(state.structuredContent["revision"], self.rev)
                self.assertIn("plan", state.structuredContent)
                route = dict(revision=self.rev, entry=4, points=[[7.95, 6.45], [6.42, 6.45]])
                proposal = await session.call_tool("planfilm_propose_route", route)
                self.assertEqual(proposal.structuredContent["parent"], self.rev)
                self.assertGreater(proposal.structuredContent["frames"], 0)
                status = (await session.call_tool("planfilm_status", {})).structuredContent
                self.assertNotIn("plan", status)
                self.assertTrue(status["pending"])
                self.assertFalse(status["approved"])

                # These operations are performed in the Studio, outside the MCP bridge.
                review = self.ws.control("review", self.rev)
                updated = self.ws.save(review["proposal"], expected=self.rev)["revision"]
                self.assertNotEqual(updated, self.rev)
                job = dict(revision=updated, kind="walk")
                denied = await session.call_tool("planfilm_render", job)
                self.assertTrue(denied.isError)
                self.assertIn("403", denied.content[0].text)
                self.ws.control("approve", updated)
                self.render.return_value = dict(file="walk.mp4", quality="draft", revision=updated)
                rendered = await session.call_tool("planfilm_render", job)
                self.assertEqual(rendered.structuredContent["revision"], updated)
                repeated = await session.call_tool("planfilm_render", job)
                self.assertTrue(repeated.isError)
                self.assertIn("403", repeated.content[0].text)
                status = (await session.call_tool("planfilm_status", {})).structuredContent
                self.assertFalse(status["approved"])
                self.render.assert_called_once()

        asyncio.run(asyncio.wait_for(run(), timeout=30))
