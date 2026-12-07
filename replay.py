"""Record what Vault Brain shows, and play it back later (for demos: no real meeting needed).

  python3 replay.py record demo.jsonl          # until Ctrl-C: every event, timed, with note paths
  python3 replay.py play demo.jsonl --speed 4  # sends them again to the running server

The public demo: a made-up vault and meeting, on a second server so your own vault is untouched:
  VAULT_BRAIN_PORT=8766 python3 server.py "demo/Demo Vault" # then open http://127.0.0.1:8766/
  python3 replay.py play demo/board-meeting.jsonl --port 8766

Notes light on playback only if the same vault-relative paths exist in the vault being watched.
"""
import argparse, json, time, urllib.request

BASE = "http://127.0.0.1:8765"  # --port changes it
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def note_names():
    graph = json.load(web.open(BASE + "/graph", timeout=5))
    return {n["id"]: n["path"] + ".md" for n in graph["nodes"]}


def record(file):
    names, t0 = note_names(), time.time()
    with open(file, "a") as out:
        for raw in web.open(BASE + "/events", timeout=None):
            line = raw.decode().strip()
            if not line.startswith("data:"):
                continue
            e = json.loads(line[5:])
            if e.get("reload"):
                names = note_names()  # indices move when notes are added
            if "i" in e:
                if e["i"] not in names:
                    names = note_names()
                e["path"] = names.get(e.pop("i"))
            if e.get("build") or e.get("reload") or e.get("path", "") is None:
                continue
            out.write(json.dumps({"t": round(time.time() - t0, 2), **e}) + "\n")
            out.flush()


def body(e):
    """Turn a recorded /events message back into what /touch accepts."""
    tag = {"agent": e.get("agent"), "color": e.get("color")}
    if "meeting" in e:
        return {"meeting": e["meeting"]}
    if "activity" in e:
        return {**tag, "activity": e["activity"]}
    if "path" in e:
        kind = e.get("kind") or ("write" if e.get("write") else "read")
        return {**tag, "path": e["path"], "action": "write" if kind != "read" else "read",
                **({"tool_name": "Edit"} if kind == "edit" else {})}
    return None


def play(file, speed, skip):
    events = [json.loads(l) for l in open(file) if l.strip()]
    start, last = time.time(), None
    for e in events:
        b = body(e)
        if b is None:
            continue
        gap = e["t"] - (last if last is not None else e["t"])
        last = e["t"]
        time.sleep(min(gap, skip) / speed)  # long silences (a slow model) are cut to `skip` seconds
        web.open(urllib.request.Request(BASE + "/touch", json.dumps(b).encode(),
                                        {"Content-Type": "application/json"}), timeout=5).read()
    print(f"played {len(events)} events in {time.time() - start:.0f} s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["record", "play"])
    ap.add_argument("file")
    ap.add_argument("--speed", type=float, default=1, help="playback speed, e.g. 4 = four times faster")
    ap.add_argument("--port", type=int, default=8765, help="the Vault Brain server's port")
    ap.add_argument("--skip", type=float, default=8, help="cap any pause at this many seconds (before speed)")
    a = ap.parse_args()
    BASE = f"http://127.0.0.1:{a.port}"
    try:
        record(a.file) if a.mode == "record" else play(a.file, a.speed, a.skip)
    except KeyboardInterrupt:
        pass
