#!/usr/bin/env python3
"""Usage: python3 server.py /path/to/vault   then open http://127.0.0.1:8765"""
import json, os, queue, re, sys, threading, time
from hook import WRITERS, note_paths  # hook.py next to this file
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

if len(sys.argv) < 2 or not Path(sys.argv[1]).expanduser().is_dir():
    sys.exit("Usage: python3 server.py /path/to/vault   (the folder must exist)")
VAULT = Path(sys.argv[1]).expanduser().resolve()
HERE = Path(__file__).resolve().parent
def key_of(path):  # macOS and Windows ignore letter case in file names, so the index does too
    k = os.path.normcase(str(path))
    return k.lower() if sys.platform == "darwin" else k


PORT = int(os.environ.get("VAULT_BRAIN_PORT", 8765))  # changed only by the tests
# Optional: names that may view (not post), one per line, e.g. a Tailscale serve name such as mac.tailnet.ts.net
VIEW_HOSTS = {l.strip() for l in (HERE / "view-hosts.txt").read_text("utf-8").splitlines() if l.strip() and not l.startswith("#")} if (HERE / "view-hosts.txt").is_file() else set()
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
    index = {key_of(p): i for i, p in enumerate(files)}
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
            b = (HERE / "index.html").stat().st_mtime_ns  # pages left open (wallpaper) reload themselves when the page file changes
            if b != build[0]: build[0] = b; broadcast({"build": b})
            now = signature()
            if now != last:
                last = now
                refresh()
        except OSError:
            pass

clients = []
build = [(HERE / "index.html").stat().st_mtime_ns]
busy = {}  # session_id -> last event time, for sessions that have not answered yet

DOING = {"Read": "READ", "Edit": "EDIT", "Write": "EDIT", "Grep": "SEARCH",
         "Glob": "SEARCH", "WebSearch": "SEARCH", "WebFetch": "READ"}

def broadcast(message):
    for q in list(clients): q.put(json.dumps(message))

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def local(self, view=False):  # view: also a name from view-hosts.txt (reading only; posting stays on this machine)
        host = self.headers.get("Host")
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}") or view and host in VIEW_HOSTS
    def send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if not self.local(view=True): return self.send_error(403)
        page = {"/": "index.html", "/v2": "index.html"}.get(self.path)  # /v2: older links and wallpapers
        if page: return self.send((HERE / page).read_bytes(), "text/html; charset=utf-8")
        if self.path == "/graph": return self.send(json.dumps(graph).encode(), "application/json")
        if self.path.startswith("/note?"):  # a meeting's live transcript: only notes already in the index
            p = Path(parse_qs(urlsplit(self.path).query).get("path", [""])[0]).expanduser()
            p = (p if p.is_absolute() else VAULT / p).resolve()
            if key_of(p) not in index and p.is_file(): refresh()  # minutes created a moment ago
            if key_of(p) not in index: return self.send_error(404)
            return self.send(p.read_bytes(), "text/plain; charset=utf-8")
        if self.path.startswith("/img?"):  # a design meeting's thumbnails: images inside the vault only
            p = Path(parse_qs(urlsplit(self.path).query).get("path", [""])[0]).expanduser()
            p = (p if p.is_absolute() else VAULT / p).resolve()  # a relative path is inside the vault, as for /note?
            kinds = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
            if VAULT not in p.parents or p.suffix.lower() not in kinds or not p.is_file(): return self.send_error(404)
            return self.send(p.read_bytes(), kinds[p.suffix.lower()])
        if self.path != "/events": return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        q = queue.Queue(); clients.append(q); q.put(json.dumps({"build": build[0]}))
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
            if not 0 < size <= 4 << 20: raise ValueError("bad size")  # older hooks send whole tool results
            data = json.loads(self.rfile.read(size))
            agent = str(data.get("agent") or "Claude Code")[:40]
            color = data.get("color")  # optional core color for a new agent, e.g. a board-room member
            tag = {"color": color} if isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}|rainbow", color) else {}
            if "meeting" in data:  # board room: {"title", "speaker"} while a meeting runs, null when it ends
                m = data["meeting"]
                broadcast({"meeting": {"title": str(m.get("title") or "Board meeting")[:80],
                                       "speaker": str(m.get("speaker") or "")[:40],
                                       "minutes": str(m.get("minutes") or "")[:1000],
                                       "progress": str(m.get("progress") or "")[:60],
                                       "kind": "design" if m.get("kind") == "design" else "",
                                       "images": [{"seat": str(i.get("seat"))[:40], "path": str(i.get("path"))[:400]}
                                                  for i in (m.get("images") if isinstance(m.get("images"), list) else [])[:24] if isinstance(i, dict) and i.get("path")],
                                       "chair": str(m.get("chair") or "")[:40], "with": str(m.get("with") or "")[:40],
                                       "members": [{"name": str(p["name"])[:40], "manual": bool(p.get("manual")),
                                                    "color": p.get("color") if isinstance(p.get("color"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}|rainbow", p["color"]) else ""}
                                                   for p in (m.get("members") if isinstance(m.get("members"), list) else [])[:8] if isinstance(p, dict) and p.get("name")]} if isinstance(m, dict) else None})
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
            if activity: broadcast({"agent": agent, "activity": str(activity), **tag})
            # Which notes it touched: hook.py sends their paths; older hooks send the whole event.
            if event in (None, "PostToolUse", "UserPromptSubmit"):  # the prompt: notes attached with @
                write = data.get("action") == "write" or tool in WRITERS or str(tool).endswith(("write_note", "patch_note"))
                # kind: read, edit or write; "write" stays for older pages and other clients.
                kind = "edit" if tool in ("Edit", "MultiEdit") else "write" if write else "read"
                given = [p for p in [data.get("path")] + list(data.get("paths") or []) if isinstance(p, str)]
                for path in given + note_paths(data, str(VAULT)):  # hook.py sends resolved paths; older hooks send the whole event
                    p = Path(path).expanduser()
                    p = (p if p.is_absolute() else VAULT / p).resolve()  # Obsidian connectors give vault-relative paths
                    key = key_of(p)
                    inside = key.startswith(key_of(VAULT) + os.sep) and not any(x.startswith(".") for x in key[len(key_of(VAULT)) + 1:].split(os.sep))
                    if key not in index and inside and key.endswith(".md") and p.is_file():
                        refresh()  # a note created a moment ago
                    i = index.get(key)
                    if i is not None: broadcast({"i": i, "agent": agent, "write": write, "kind": kind, **tag})
        except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError):
            pass
        self.send_response(204); self.end_headers()

threading.Thread(target=watch, daemon=True).start()
print(f"{len(graph['nodes'])} notes, {len(graph['links'])} links -> http://127.0.0.1:{PORT}")
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
