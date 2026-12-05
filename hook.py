#!/usr/bin/env python3
"""Claude Code hook: tell Vault Brain what happened. Sends only the event, tool name, session id and
the paths of Markdown files the AI used. Prompts, file contents and tool output are never sent."""
import json, os, re, sys, urllib.request

WRITERS = ("Edit", "Write", "MultiEdit", "NotebookEdit")  # these and Read name their file; their text is not scanned
NAMED = ("file_path", "path", "notebook_path", "file", "filepath", "note", "filename")
STOP = re.compile(r"[\s\"'`=,;]")  # where a path in a command or a line of output may begin; not ( [ or <, so a Markdown link inside a note's text is not a read
MAX_NOTES, MAX_SCAN, MAX_HITS, LOOKBACK = 60, 1_000_000, 3000, 400


def strings(v):
    if isinstance(v, str): yield v
    elif isinstance(v, dict):
        for x in v.values(): yield from strings(x)
    elif isinstance(v, list):
        for x in v: yield from strings(x)


def note_paths(data, vault=None):
    """Absolute paths of existing Markdown files the AI used. Looks at the tool's own path arguments, and
    (except for Read and the writers, whose text is the note's content) at every ".md" in the tool's
    input and output and in the prompt (@-mentioned files): for each it tries the text before ".md" from
    each place a path may begin, longest first, relative to the session's folder and to the vault, and
    keeps the first that is a real file. So spaces, quotes, ./, ~, grep's file:line: and paths relative
    to the vault (Obsidian connectors) all work, and nothing but real paths leaves this function."""
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    inp = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    cmd = inp.get("command") if isinstance(inp.get("command"), str) else ""
    # folders a shell command moves into ("cd Inbox && cat Plain.md"), relative to the session's folder
    cds = [os.path.join(cwd, os.path.expanduser(d.strip("\"'"))) for d in re.findall(r"\bcd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", cmd)]
    bases = [b for b in [cwd, vault] + cds if b]
    found, seen = [], set()

    def real(p):
        p = os.path.expanduser(p.strip().replace("\\ ", " "))  # shell-escaped spaces
        for full in ([p] if os.path.isabs(p) else [os.path.join(b, p) for b in bases]):
            for f in (full, full + ".md"):
                if f.lower().endswith(".md") and os.path.isfile(f): return os.path.normpath(f)

    def add(f):
        if f and f not in seen and len(found) < MAX_NOTES: seen.add(f); found.append(f)

    for k in NAMED:  # the tool's own path arguments, absolute or relative to the vault
        if isinstance(inp.get(k), str): add(real(inp[k]))
    for k in ("paths", "files", "file_paths"):
        for p in inp.get(k) or []:
            if isinstance(p, str): add(real(p))
    texts = [data.get("prompt")] if isinstance(data.get("prompt"), str) else []
    if data.get("tool_name") not in WRITERS + ("Read",):
        for t in strings([inp, data.get("tool_response")]):
            texts.append(t)
            if t.lstrip()[:1] in ("[", "{") and len(t) < MAX_SCAN:  # JSON text, e.g. a connector's result: escaped names like caf\u00e9
                try: texts += list(strings(json.loads(t)))
                except ValueError: pass
    budget, hits = MAX_SCAN, 0
    for s in texts:
        s = s[:budget]; budget -= len(s)
        for m in re.finditer(r"\.md(?![\w.])", s, re.I):
            hits += 1
            if hits > MAX_HITS: return found
            end, line0 = m.end(), max(s.rfind("\n", 0, m.start()), s.rfind("\r", 0, m.start()), m.start() - LOOKBACK - 1) + 1
            starts = [line0] + [x.end() for x in STOP.finditer(s, line0, m.start())]
            for st in starts:  # longest candidate first; strip a leading @ (prompt mentions) and grep's ./
                f = real(s[st:end].lstrip("@"))
                if f: add(f); break
            if len(found) >= MAX_NOTES: return found
        if budget <= 0: break
    return found


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin.buffer)
        args = sys.argv[1:]
        vault = args[args.index("--vault-brain") + 1] if "--vault-brain" in args[:-1] else None
        out = {k: data[k] for k in ("hook_event_name", "tool_name", "session_id") if k in data}
        paths = note_paths(data, vault)
        if paths: out["paths"] = paths
        # An empty ProxyHandler keeps this on the machine even when a proxy is configured.
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            urllib.request.Request("http://127.0.0.1:%d/touch" % int(os.environ.get("VAULT_BRAIN_PORT", 8765)), json.dumps(out).encode(),
                                   {"Content-Type": "application/json"}), timeout=1)
    except Exception:
        pass  # a hook must never get in Claude's way, including when the viewer is off
