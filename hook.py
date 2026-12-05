#!/usr/bin/env python3
"""Claude Code hook: tell Vault Brain what happened. Sends only the event, tool name, file path and session id."""
import json, os, sys, urllib.request

try:
    data = json.load(sys.stdin.buffer)
    out = {k: data[k] for k in ("hook_event_name", "tool_name", "session_id") if k in data}
    path = (data.get("tool_input") or {}).get("file_path")
    if path:
        out["tool_input"] = {"file_path": path}
    # An empty ProxyHandler keeps this on the machine even when a proxy is configured.
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        urllib.request.Request("http://127.0.0.1:%d/touch" % int(os.environ.get("VAULT_BRAIN_PORT", 8765)), json.dumps(out).encode(),
                               {"Content-Type": "application/json"}), timeout=1)
except Exception:
    pass  # a hook must never get in Claude's way, including when the viewer is off
