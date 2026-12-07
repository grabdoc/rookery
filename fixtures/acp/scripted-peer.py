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
        if Path(__file__).resolve().parent.name == "auth":
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"],
                              "error": {"code": -32000, "message": "Authentication required: credential-canary"}}), flush=True)
            continue
        assert not any(os.getenv(key) for key in ("GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "GH_CONFIG_DIR"))
        assert os.environ.get("GIT_ALLOW_PROTOCOL") == ""
        workspace = Path(request["params"]["cwd"])
        result = {"sessionId": "fixture", "modes": {"currentModeId": "workspace-write",
                  "availableModes": [{"id": "workspace-write", "name": "Agent"}]}}
    elif method in ("authenticate", "session/set_mode"):
        result = {}
    elif method == "session/prompt":
        failure = Path(__file__).resolve().parent.name
        if failure == "timeout":
            time.sleep(30)
        if failure == "cancel":
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": {"stopReason": "cancelled"}}), flush=True)
            continue
        assert "empty" in str(request["params"]["prompt"])
        source = workspace / "first_line.py"
        if failure == "malformed":
            source.unlink()
        else:
            source.write_text(source.read_text().replace("text.splitlines()[0]", 'text.splitlines()[0] if text else ""'))
        result = {"stopReason": "end_turn"}
    else:
        raise ValueError(f"Unexpected ACP method {method}")
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
