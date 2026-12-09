"""In-process JSON-RPC request/response transport for the brief's agent handoffs."""
from collections import deque
from itertools import count
import json


class Bus:
    def __init__(self):
        self.handlers = {}
        self.ids = count(1)
        self.trace = deque(maxlen=128)

    def register(self, recipient, method, handler):
        key = (recipient, method)
        if key in self.handlers:
            raise ValueError(f"Duplicate agent method: {key}")
        self.handlers[key] = handler

    @staticmethod
    def wire(obj):
        return json.loads(json.dumps(obj, allow_nan=False))

    def call(self, sender, recipient, method, **body):
        request = self.wire({"jsonrpc": "2.0", "id": next(self.ids),
                             "method": method, "params": {
                                 "sender": sender, "recipient": recipient, "body": body}})
        params = request["params"]
        handler = self.handlers.get((params["recipient"], request["method"]))
        response = {"jsonrpc": "2.0", "id": request["id"]}
        if handler is None:
            response["error"] = {"code": -32601, "message": "Unknown agent method"}
        else:
            response["result"] = handler(**params["body"])
        response = self.wire(response)
        self.trace.append((request, response))
        if "error" in response:
            raise RuntimeError(response["error"]["message"])
        return response["result"]
