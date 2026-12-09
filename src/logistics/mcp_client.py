"""A small synchronous client for the official MCP SDK's stdio server."""
import json
from itertools import count
from pathlib import Path
import select
import subprocess
import sys


class Tools:
    def __init__(self, timeout=8.):
        self.timeout = timeout
        self.proc = None
        self.ids = count(1)

    def _write(self, msg):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
        self.proc.stdin.flush()

    def _call(self, method, params):
        request_id = next(self.ids)
        self._write({"id": request_id, "method": method, "params": params})
        if not select.select([self.proc.stdout], [], [], self.timeout)[0]:
            raise TimeoutError(f"MCP timeout: {method}")
        line = self.proc.stdout.readline()
        if not line:
            raise EOFError("MCP server closed its stream")
        response = json.loads(line)
        if response.get("id") != request_id or "error" in response:
            raise RuntimeError(f"MCP request failed: {response.get('error', 'bad response id')}")
        return response["result"]

    def _start(self):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "src.logistics.mcp_server"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
            stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parents[2],
        )
        init = self._call("initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "kovai-auditor", "version": "1.0.0"},
        })
        if "tools" not in init["capabilities"]:
            raise RuntimeError("MCP server did not advertise tools")
        self._write({"method": "notifications/initialized"})

    def inspect_plan(self, **arguments):
        try:
            if self.proc is None:
                self._start()
            result = self._call("tools/call", {"name": "inspect_plan", "arguments": arguments})
            if result.get("isError"):
                raise RuntimeError("MCP inspection rejected tool call")
            data = result.get("structuredContent")
            if not isinstance(data, dict) or not isinstance(data.get("approved"), bool):
                raise RuntimeError("MCP inspection returned an invalid approval")
            if data.get("order_id") != arguments["order_id"] or data.get("drone_id") != arguments["drone_id"]:
                raise RuntimeError("MCP approval is for a different proposal")
            return data
        except (OSError, RuntimeError, ValueError, KeyError, EOFError):
            self.close()
            return {"approved": False, "reason": "mcp_unavailable"}

    def close(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        proc.stdin.close()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        proc.stdout.close()
