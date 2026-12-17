from __future__ import annotations
import sys
import json
from .rpc import JsonRpcIO
from .engine import PolicyEngine

def main():
    rpc = JsonRpcIO()
    engine = PolicyEngine(rpc)

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue

        try:
            req = json.loads(line)
        except Exception as e:
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "health":
            rpc.write_response(req_id, {"ok": True})
        elif method == "reload_policy":
            engine.reload_policy(params.get("policy"))
            rpc.write_response(req_id, {"ok": True, "summary": "Policy updated."})
        elif method == "deliver":
            kind = params.get("kind", "")
            vnow = params.get("virtual_now", "")
            payload = params.get("payload", {})
            try:
                res = engine.handle_event(kind, vnow, payload)
                rpc.write_response(req_id, res)
            except Exception as e:
                rpc.write_response(req_id, {"status": "rejected", "summary": f"Internal error: {str(e)}"})
        else:
            rpc.write_response(req_id, error={"code": -32601, "message": f"Method {method} not found"})

if __name__ == "__main__":
    main()
