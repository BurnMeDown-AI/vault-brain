#!/usr/bin/env python3
"""python3 test.py  - checks the server, the hook and the installer without touching your settings."""
import json, os, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 18765
BASE = f"http://127.0.0.1:{PORT}"
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def status(path, data=None, headers={}):
    try:
        with web.open(urllib.request.Request(BASE + path, data, headers), timeout=3) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def server_and_hook(tmp):
    vault = tmp / "My Vault"
    vault.mkdir()
    (vault / "A.md").write_text("see [[B]]", "utf-8")
    (vault / "B.md").write_text("caf\u00e9", "utf-8")
    env = {**os.environ, "VAULT_BRAIN_PORT": str(PORT)}
    server = subprocess.Popen([sys.executable, str(HERE / "server.py"), str(vault)], env=env,
                              stdout=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                graph = json.load(web.open(BASE + "/graph", timeout=1))
                break
            except OSError:
                time.sleep(0.2)
        assert len(graph["nodes"]) == 2 and graph["links"] == [[0, 1]]
        assert status("/") == 200 and status("/v2") == 200
        assert status("/../server.py") == 404
        assert status("/graph", headers={"Host": "evil.example"}) == 403
        assert status("/touch", b"{}", {"Origin": "http://evil.example"}) == 403
        events = web.open(BASE + "/events", timeout=5)
        time.sleep(0.3)
        call = {"hook_event_name": "PostToolUse", "tool_name": "Read", "prompt": "secret",
                "tool_input": {"file_path": str(vault / "B.md")}}
        subprocess.run([sys.executable, str(HERE / "hook.py")], input=json.dumps(call).encode(),
                       env=env, check=True, timeout=10)
        seen = []
        while not any('"i": 1' in line for line in seen):
            seen.append(events.readline().decode())
        assert '"kind": "read"' in seen[-1] and "secret" not in "".join(seen)
        call = {"hook_event_name": "PostToolUse", "tool_name": "Edit", "tool_input": {"file_path": str(vault / "A.md")}}
        subprocess.run([sys.executable, str(HERE / "hook.py")], input=json.dumps(call).encode(),
                       env=env, check=True, timeout=10)
        while not any('"i": 0' in line for line in seen):
            seen.append(events.readline().decode())
        assert '"kind": "edit"' in seen[-1]
        # Two sessions: the first to answer must not end the glow while the other still works.
        n = len(seen)
        calls = [{"hook_event_name": ev, "session_id": sid} for sid, ev in
                 (("s1", "UserPromptSubmit"), ("s2", "UserPromptSubmit"), ("s1", "Stop"), ("s2", "Stop"))]
        calls.append({"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {"file_path": str(vault / "B.md")}})
        for c in calls:
            subprocess.run([sys.executable, str(HERE / "hook.py")], input=json.dumps(c).encode(), env=env, check=True, timeout=10)
        while '"i": 1' not in seen[-1]:
            seen.append(events.readline().decode())
        assert sum("ANSWER" in line for line in seen[n:]) == 1
    finally:
        server.kill()
        server.wait()


def installer(tmp):
    config = tmp / "claude"
    config.mkdir()
    mine = {"model": "x", "hooks": {"PostToolUse": [{"matcher": "Write",
            "hooks": [{"type": "command", "command": "echo mine"}]}]}}
    settings = config / "settings.json"
    settings.write_text(json.dumps(mine), "utf-8")
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(config)}
    run = lambda *a: subprocess.run([sys.executable, str(HERE / "install.py"), *a], env=env,
                                    capture_output=True, timeout=30)
    for _ in range(2):  # a second run must not add duplicates
        assert run(str(tmp), "--no-autostart", "--no-start").returncode == 0
    hooks = json.loads(settings.read_text("utf-8"))["hooks"]
    assert [len(hooks[e]) for e in ("UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop")] == [1, 1, 2, 1]
    assert run("--uninstall", "--no-autostart").returncode == 0
    assert json.loads(settings.read_text("utf-8")) == mine
    settings.write_text("{ broken", "utf-8")
    assert run(str(tmp), "--no-autostart", "--no-start").returncode != 0
    assert settings.read_text("utf-8") == "{ broken"


def login_item(tmp):
    # Skipped on macOS and Windows: there it would replace a real login item.
    if sys.platform == "darwin" or os.name == "nt":
        return
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp / "cfg")}
    path = tmp / "cfg/autostart/vault-brain.desktop"
    run = lambda *a: subprocess.run([sys.executable, str(HERE / "install.py"), *a, "--no-hooks"],
                                    env=env, check=True, capture_output=True, timeout=30)
    run(str(tmp), "--no-start")
    assert "server.py" in path.read_text("utf-8")
    run("--uninstall")
    assert not path.exists()


for check in (server_and_hook, installer, login_item):
    with tempfile.TemporaryDirectory() as d:
        check(Path(d).resolve())
    print("ok", check.__name__)
