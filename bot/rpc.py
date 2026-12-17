from __future__ import annotations
import sys
import json
from typing import Any, Dict, Optional

class JsonRpcIO:
    def __init__(self):
        self._next_call_id = 1

    def read_message(self) -> Optional[Dict[str, Any]]:
        line = sys.stdin.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            return None
        return json.loads(line)

    def write_response(self, req_id: Any, result: Any = None, error: Any = None) -> None:
        payload: Dict[str, Any] = {"id": req_id}
        if error is not None:
            payload["error"] = error
        else:
            payload["result"] = result
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    def call_world(self, tool_name: str, arguments: Dict[str, Any], idempotency_key: str) -> Dict[str, Any]:
        call_id = f"call-{self._next_call_id}"
        self._next_call_id += 1
        req = {
            "id": call_id,
            "method": "world.call",
            "params": {
                "tool_name": tool_name,
                "arguments": arguments,
                "idempotency_key": idempotency_key,
            }
        }
        sys.stdout.write(json.dumps(req, ensure_ascii=False) + "\n")
        sys.stdout.flush()

        line = sys.stdin.readline()
        if not line:
            return {"ok": False, "error": "EOF received while awaiting world.call response"}
        res = json.loads(line.strip())
        return res.get("result", {})
