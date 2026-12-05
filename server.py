#!/usr/bin/env python3
"""Usage: python3 server.py /path/to/vault   then open http://127.0.0.1:8765"""
import json, os, queue, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if len(sys.argv) < 2 or not Path(sys.argv[1]).expanduser().is_dir():
    sys.exit("Usage: python3 server.py /path/to/vault   (the folder must exist)")
VAULT = Path(sys.argv[1]).expanduser().resolve()
HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("VAULT_BRAIN_PORT", 8765))  # changed only by the tests
def note_files():
    return sorted(p for p in VAULT.rglob("*.md")
                  if not any(x.startswith(".") for x in p.relative_to(VAULT).parts))

def signature():
    out = []
    for p in note_files():
        try: out.append((str(p), p.stat().st_mtime_ns))
        except OSError: pass  # removed while we were looking
    return out

def scan():
    files, texts = [], []
    for p in note_files():
        try: texts.append(p.read_text("utf-8", "ignore")); files.append(p)
        except OSError: pass
    index = {os.path.normcase(str(p)): i for i, p in enumerate(files)}
    names = {}
    for i, p in enumerate(files):
        names.setdefault(p.stem.lower(), i)
        names[p.relative_to(VAULT).with_suffix("").as_posix().lower()] = i
    links, nodes = set(), []
    for i, p in enumerate(files):
        for m in re.findall(r"\[\[([^\]\|#]+)", texts[i]):
            j = names.get(m.strip().rstrip("\\").lower().removesuffix(".md"))
            if j is not None and j != i:
                links.add(tuple(sorted((i, j))))
        rel = p.relative_to(VAULT)
        nodes.append({"id": i, "name": p.stem, "path": rel.with_suffix("").as_posix(),
                      "folder": rel.parts[0] if len(rel.parts) > 1 else "(root)"})
    return index, {"vault": VAULT.name, "nodes": nodes, "links": sorted(links)}

index, graph = scan()
lock = threading.Lock()

def refresh():
    """Rescan; tell open pages only if notes or links actually changed."""
    global index, graph
    with lock:
        new_index, new_graph = scan()
        changed = new_graph != graph
        index, graph = new_index, new_graph
    if changed: broadcast({"reload": True})

def watch():
    last = signature()
    while True:
        time.sleep(3)
        try:
            now = signature()
            if now != last:
                last = now
                refresh()
        except OSError:
            pass

clients = []
busy = {}  # session_id -> last event time, for sessions that have not answered yet

DOING = {"Read": "READ", "Edit": "EDIT", "Write": "EDIT", "Grep": "SEARCH",
         "Glob": "SEARCH", "WebSearch": "SEARCH", "WebFetch": "READ"}

def broadcast(message):
    for q in list(clients): q.put(json.dumps(message))

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def local(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
    def send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if not self.local(): return self.send_error(403)
        page = {"/": "index.html", "/v2": "index.html"}.get(self.path)  # /v2: older links and wallpapers
        if page: return self.send((HERE / page).read_bytes(), "text/html; charset=utf-8")
        if self.path == "/graph": return self.send(json.dumps(graph).encode(), "application/json")
        if self.path != "/events": return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        q = queue.Queue(); clients.append(q)
        try:
            while True:
                try: msg = f"data: {q.get(timeout=15)}\n\n"
                except queue.Empty: msg = ": ping\n\n"
                self.wfile.write(msg.encode()); self.wfile.flush()
        except OSError:
            clients.remove(q)
    def do_POST(self):
        # Browsers send Origin on cross-site posts; the hook does not.
        if not self.local() or self.headers.get("Origin") or self.path != "/touch":
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536: raise ValueError("bad size")
            data = json.loads(self.rfile.read(size))
            agent = str(data.get("agent") or "Claude Code")[:40]
            event, tool = data.get("hook_event_name"), data.get("tool_name")
            # What the AI is doing. THINK is inferred: it is the gap between actions.
            activity = data.get("activity")
            if event == "PreToolUse": activity = DOING.get(tool, "RUN")
            elif event in ("UserPromptSubmit", "PostToolUse"): activity = "THINK"
            elif event == "Stop": activity = "ANSWER"
            # Every Claude Code session shares one name, so pass on an answer only when no other
            # session is still working. One that closed without answering is dropped after 5 minutes.
            sid, now = data.get("session_id"), time.monotonic()
            if sid and activity:
                for s, t in list(busy.items()):
                    if now - t > 300: busy.pop(s, None)
                if activity == "ANSWER": busy.pop(sid, None)
                else: busy[sid] = now
                if activity == "ANSWER" and busy: activity = None
            if activity: broadcast({"agent": agent, "activity": str(activity)})
            # Which note it touched.
            path = data.get("path")
            if event in (None, "PostToolUse"):
                path = path or data.get("tool_input", {}).get("file_path")
                key = os.path.normcase(str(Path(path).resolve())) if path else None
                if key and key not in index and key.endswith(".md") and Path(key).is_file():
                    refresh()  # a note created a moment ago
                i = index.get(key)
                if i is not None:
                    write = data.get("action") == "write" or tool in ("Edit", "Write")
                    # kind: read, edit or write; "write" stays for older pages and other clients.
                    kind = "edit" if tool == "Edit" else "write" if write else "read"
                    broadcast({"i": i, "agent": agent, "write": write, "kind": kind})
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            pass
        self.send_response(204); self.end_headers()

threading.Thread(target=watch, daemon=True).start()
print(f"{len(graph['nodes'])} notes, {len(graph['links'])} links -> http://127.0.0.1:{PORT}")
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
