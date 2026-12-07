#!/usr/bin/env python3
"""Credential-free ACP peer for the first-line integration fixture."""
import json
import os
import time
from pathlib import Path
import sys

for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    method = request["method"]
    if method == "initialize":
        result = {"protocolVersion": 1, "agentCapabilities": {},
                  "authMethods": [{"id": "api-key", "name": "Fixture key"}]}
    elif method == "session/new":
        if os.getenv("ROOKERY_FIXTURE_FAILURE") == "auth":
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"],
                              "error": {"code": -32000, "message": "Authentication required: credential-canary"}}), flush=True)
            continue
        workspace = Path(request["params"]["cwd"])
        result = {"sessionId": "fixture", "modes": {"currentModeId": "agent",
                  "availableModes": [{"id": "agent", "name": "Agent"}]}}
    elif method in ("authenticate", "session/set_mode"):
        result = {}
    elif method == "session/prompt":
        failure = os.getenv("ROOKERY_FIXTURE_FAILURE")
        if failure == "timeout":
            time.sleep(30)
        if failure == "cancel":
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": {"stopReason": "cancelled"}}), flush=True)
            continue
        assert "empty" in str(request["params"]["prompt"])
        source = workspace / "first_line.py"
        source.write_text(source.read_text().replace("text.splitlines()[0]", 'text.splitlines()[0] if text else ""'))
        result = {"stopReason": "end_turn"}
    else:
        raise ValueError(f"Unexpected ACP method {method}")
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
