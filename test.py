#!/usr/bin/env python3
"""python3 test.py  - checks the server, the hook and the installer without touching your settings."""
import json, os, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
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
    (tmp / "outside.md").write_text("not in the vault", "utf-8")
    env ={**os.environ, "VAULT_BRAIN_PORT": str(PORT)}
    hosts = HERE / "view-hosts.txt"
    assert not hosts.exists(), "move view-hosts.txt aside to run the tests"
    hosts.write_text("# a phone over Tailscale\nphone.example\n", "utf-8")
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
        # Live transcript: vault notes only, never anything outside it
        assert web.open(BASE + "/note?path=A.md", timeout=3).read() == b"see [[B]]"
        assert status("/note?path=" + urllib.parse.quote(str(vault / "B.md"))) == 200
        assert status("/note?path=../outside.md") == 404 and status("/note?path=/etc/hosts") == 404
        assert status("/note?path=A.md", headers={"Host": "evil.example"}) == 403
        (vault / "pic.png").write_bytes(b"x"); (tmp / "out.png").write_bytes(b"x")  # design thumbnails: vault images only
        assert status("/img?path=pic.png") == 200 and status("/img?path=" + urllib.parse.quote(str(vault / "pic.png"))) == 200
        assert status("/img?path=../out.png") == 404 and status("/img?path=A.md") == 404
        assert status("/touch", b"{}", {"Origin": "http://evil.example"}) == 403
        # view-hosts.txt: those names may view, never post
        assert status("/graph", headers={"Host": "phone.example"}) == 200 and status("/", headers={"Host": "phone.example"}) == 200
        assert status("/touch", b"{}", {"Host": "phone.example"}) == 403 and status("/graph", headers={"Host": "# a phone over Tailscale"}) == 403
        events = web.open(BASE + "/events", timeout=5)
        time.sleep(0.3)
        call = {"hook_event_name": "PostToolUse", "tool_name": "Read", "prompt": "secret",
                "tool_input": {"file_path": str(vault / "B.md")}}
        subprocess.run([sys.executable, str(HERE / "hook.py"), "--vault-brain", str(vault)], input=json.dumps(call).encode(),
                       env=env, check=True, timeout=10)
        seen = []
        while not any('"i": 1' in line for line in seen):
            seen.append(events.readline().decode())
        assert '"kind": "read"' in seen[-1] and "secret" not in "".join(seen)
        call = {"hook_event_name": "PostToolUse", "tool_name": "Edit", "tool_input": {"file_path": str(vault / "A.md")}}
        subprocess.run([sys.executable, str(HERE / "hook.py"), "--vault-brain", str(vault)], input=json.dumps(call).encode(),
                       env=env, check=True, timeout=10)
        while not any('"i": 0' in line for line in seen):
            seen.append(events.readline().decode())
        assert '"kind": "edit"' in seen[-1]
        # Notes found by a shell search, opened by a command, or named relative to the vault (Obsidian connector)
        # light up; a note that is only mentioned inside a Read's text does not.
        (vault / "C.md").write_text("x", "utf-8"); (vault / "D.md").write_text("x", "utf-8")
        n = len(seen)
        for c in [{"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {"file_path": str(vault / "A.md")},
                   "tool_response": {"file": {"content": "see " + str(vault / "D.md")}}},
                  {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "grep -rl cafe " + str(vault)},
                   "tool_response": {"stdout": str(vault / "B.md") + "\n" + str(vault / "C.md") + ":3:secret line"}},
                  {"hook_event_name": "PostToolUse", "tool_name": "mcp__obsidian__read_note", "tool_input": {"path": "A.md"}}]:
            subprocess.run([sys.executable, str(HERE / "hook.py"), "--vault-brain", str(vault)], input=json.dumps(c).encode(), env=env, check=True, timeout=10)
        # older curl-style hooks send the whole event, results included, straight to the server
        assert status("/touch", json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "cat '" + str(vault / "B.md") + "'"}}).encode()) == 204
        if sys.platform == "darwin":  # letter case does not matter in file names here
            assert status("/touch", json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {"file_path": str(vault / "a.md")}}).encode()) == 204
        want = ['"i": 0', '"i": 1', '"i": 2', '"i": 0', '"i": 1'] + (['"i": 0'] if sys.platform == "darwin" else [])  # Read A; grep B, C; connector A; cat B; a.md
        got = []
        while len(got) < len(want):
            line = events.readline().decode()
            seen.append(line)
            if '"i":' in line: got.append(line)
        assert [w in g for w, g in zip(want, got)] == [True] * len(want), got
        assert "secret" not in "".join(seen[n:]) and '"i": 3' not in "".join(seen[n:])
        # Two sessions: the first to answer must not end the glow while the other still works.
        n = len(seen)
        calls = [{"hook_event_name": ev, "session_id": sid} for sid, ev in
                 (("s1", "UserPromptSubmit"), ("s2", "UserPromptSubmit"), ("s1", "Stop"), ("s2", "Stop"))]
        calls.append({"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {"file_path": str(vault / "B.md")}})
        for c in calls:
            subprocess.run([sys.executable, str(HERE / "hook.py"), "--vault-brain", str(vault)], input=json.dumps(c).encode(), env=env, check=True, timeout=10)
        while len(seen) == n or '"i": 1' not in seen[-1]:
            seen.append(events.readline().decode())
        assert sum("ANSWER" in line for line in seen[n:]) == 1, [l for l in seen[n:] if l.strip()]
        # Board room: a meeting banner, a member's own core color, and a bad color dropped.
        n = len(seen)
        for body in [{"meeting": {"title": "Plan", "speaker": "Gemini", "progress": "Round 1 of 2 · turn 3 of 9" + "x" * 80,
                                  "chair": "Claude", "with": "Qwen", "members": [{"name": "Claude", "color": "#D97757"}, {"name": "Muse", "color": "bad;", "manual": 1}, "junk"]}},
                     {"agent": "Gemini", "color": "#ff6fb5", "activity": "THINK"},
                     {"agent": "Odd", "color": "red;x", "activity": "THINK"},
                     {"agent": "Rain", "color": "rainbow", "activity": "THINK"}, {"meeting": None}]:
            assert status("/touch", json.dumps(body).encode()) == 204
        while len(seen) == n or '"meeting": null' not in seen[-1]:
            seen.append(events.readline().decode())
        got = "".join(seen[n:])
        assert r'"progress": "Round 1 of 2 \u00b7 turn 3 of 9' + "x" * 34 + '"' in got and '"speaker": "Gemini"' in got and '"color": "#ff6fb5"' in got and '"color": "rainbow"' in got and "red;x" not in got and '"with": "Qwen"' in got and '"chair": "Claude"' in got \
            and '{"name": "Muse", "manual": true, "color": ""}' in got and '"junk"' not in got and "bad;" not in got, got
    finally:
        server.kill()
        hosts.unlink()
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
    assert all(h["hooks"][-1]["args"][1:] == ["--vault-brain", str(tmp.resolve())] for e in ("UserPromptSubmit", "Stop") for h in hooks[e])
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


def note_paths(tmp):
    """Every way an AI can name a note; and what must not count as a read."""
    sys.path.insert(0, str(HERE)); import hook
    V, O = tmp / "My Vault", tmp / "repo"
    for n in ["In/Plain.md", "In/With Space.md", "In/Brad's note.md", "In/caf\u00e9.md", "P/Deep/Nested.md", "Upper.MD",
              "P/a (draft).md", "P/linked.md", "In/Plain.md.bak"]:
        (V / n).parent.mkdir(parents=True, exist_ok=True); (V / n).write_text("x", "utf-8")
    O.mkdir()
    A = lambda n: os.path.normpath(str(V / n))
    def check(data, want):
        got = hook.note_paths({"cwd": str(O), **data}, str(V))
        assert sorted(got) == sorted(map(A, want)), (data, got)
    post = lambda tool, inp, resp=None, **kw: {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": inp, "tool_response": resp, **kw}
    check(post("Read", {"file_path": A("In/Plain.md")}, {"file": {"content": "see " + A("P/linked.md")}}), ["In/Plain.md"])
    check(post("Write", {"file_path": A("In/With Space.md"), "content": A("P/linked.md")}), ["In/With Space.md"])
    check(post("Grep", {"pattern": "x"}, {"filenames": [A("In/Plain.md")], "content": A("Upper.MD") + ":3:text"}), ["In/Plain.md", "Upper.MD"])
    check(post("Bash", {"command": 'cat "' + A("In/Brad's note.md") + '" ' + A("In/With Space.md").replace(" ", "\\ ")}), ["In/Brad's note.md", "In/With Space.md"])
    check(post("Bash", {"command": "grep -rl x ."}, {"stdout": "./In/Plain.md\nP/a (draft).md\n"}, cwd=str(V)), ["In/Plain.md", "P/a (draft).md"])
    check(post("Bash", {"command": "cd In && head Plain.md"}, cwd=str(V)), ["In/Plain.md"])
    check(post("Bash", {"command": "ls In"}, {"stdout": "Plain.md"}, cwd=str(V)), [])  # bare names are a listing, not a read
    check(post("Bash", {"command": "cat " + A("In/Plain.md.bak") + " /nope/x.md"}), [])
    check(post("mcp__obsidian__read_note", {"path": "P/linked"}, [{"type": "text", "text": "[a](P/Deep/Nested.md) [b](<Upper.MD>)"}]), ["P/linked.md"])
    check(post("mcp__obsidian__search_notes", {"query": "x"}, [{"type": "text", "text": json.dumps([{"path": "In/caf\u00e9.md"}])}]), ["In/caf\u00e9.md"])
    check(post("mcp__x__ctx_execute", {"file": A("P/linked.md")}), ["P/linked.md"])
    check({"hook_event_name": "UserPromptSubmit", "prompt": "look at @In/Plain.md", "cwd": str(V)}, ["In/Plain.md"])
    check(post("Bash", {"command": "x"}, {"stdout": "\n".join([A("In/Plain.md")] * 50000)}), ["In/Plain.md"])
    assert len(hook.note_paths(post("Bash", {"command": "x"}, {"stdout": "\n".join(A(n) for n in ["In/Plain.md"] * 3 + ["Upper.MD"])}), str(V))) == 2

def replay_body(tmp):
    import replay
    assert replay.body({"t": 1, "meeting": None}) == {"meeting": None}
    assert replay.body({"agent": "Gemini", "color": "rainbow", "activity": "READ"}) == {"agent": "Gemini", "color": "rainbow", "activity": "READ"}
    assert replay.body({"agent": "A", "path": "In/x.md", "kind": "edit"})["tool_name"] == "Edit"
    assert replay.body({"agent": "A", "path": "In/x.md", "write": False})["action"] == "read"
    assert replay.body({"agent": "A", "build": 3}) is None
    demo = Path(__file__).parent / "demo"  # every note the public demo touches is in its vault
    for e in (json.loads(l) for f in demo.glob("*.jsonl") for l in open(f)):
        m = e.get("meeting") or {}
        for p in [e.get("path"), m.get("minutes")] + [i["path"] for i in m.get("images", [])]:
            assert p is None or (demo / "Demo Vault" / p).is_file(), p

for check in (server_and_hook, note_paths, installer, login_item, replay_body):
    with tempfile.TemporaryDirectory() as d:
        check(Path(d).resolve())
    print("ok", check.__name__)
