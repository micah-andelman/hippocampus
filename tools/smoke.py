"""Start an installed MCP server and check that it answers: python tools/smoke.py hippocampus serve"""
import json
import os
import subprocess
import sys
import tempfile

requests = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "1"}}},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "memory_review", "arguments": {}}},
]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    env = {**os.environ, "HIPPOCAMPUS_MEMORY_DIR": os.path.join(tmp, "memory"),
           "HIPPOCAMPUS_PROJECTS_DIR": os.path.join(tmp, "projects"), "HIPPOCAMPUS_DATA_DIR": os.path.join(tmp, "data")}
    done = subprocess.run(sys.argv[1:], input="".join(json.dumps(r) + "\n" for r in requests).encode(),
                          capture_output=True, env=env, timeout=300)
replies = {m["id"]: m for m in (json.loads(line) for line in done.stdout.decode("utf-8").splitlines() if line.strip())}
assert replies[1]["result"]["serverInfo"]["name"] == "hippocampus", done.stderr.decode(errors="replace")
names = sorted(tool["name"] for tool in replies[2]["result"]["tools"])
assert names == ["memory_read", "memory_review", "memory_save", "memory_search", "open_app", "session_read", "skill_search"], names
assert "0 memories" in replies[3]["result"]["content"][0]["text"], replies[3]
print("ok:", replies[1]["result"]["serverInfo"], names)
