#!/usr/bin/env python3
"""Set up Vault Brain on macOS, Windows or Linux.

  python3 install.py /path/to/vault     add Claude Code hooks, start at login, start now
  python3 install.py --uninstall        undo all of that
Options: --no-hooks  --no-autostart  --no-start
"""
import argparse, json, os, plistlib, shutil, socket, subprocess, sys, time, webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = str(HERE / "hook.py")
MARK = "--vault-brain"  # tags our hooks so a rerun or uninstall finds them, even after a move
EVENTS = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop")
LABEL = "local.vault-brain"
URL = "http://127.0.0.1:8765"


def merge_hooks(settings, add, vault=None):
    """Return settings with our hooks removed, then added again if `add`. Others are untouched."""
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        groups = []
        for group in hooks[event]:
            kept = [h for h in group.get("hooks", []) if MARK not in h.get("args", [])]
            if kept:
                groups.append({**group, "hooks": kept})
            elif not group.get("hooks"):
                groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if add:
        entry = {"type": "command", "command": sys.executable, "args": [HOOK, MARK] + ([str(vault)] if vault else []),
                 "async": True, "timeout": 5}
        for event in EVENTS:
            group = {"hooks": [dict(entry)]}
            if event.endswith("ToolUse"):
                group["matcher"] = "*"
            hooks.setdefault(event, []).append(group)
    if hooks:
        settings["hooks"] = hooks
    else:
        settings.pop("hooks", None)
    return settings


def set_hooks(add, vault=None):
    path = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    if not path.exists() and not add:
        return
    try:
        old = path.read_text("utf-8") if path.exists() else ""
        new = json.dumps(merge_hooks(json.loads(old or "{}"), add, vault), indent=2, ensure_ascii=False) + "\n"
    except (ValueError, AttributeError, TypeError) as e:
        sys.exit(f"{path} is not a settings file I understand, so I left it alone: {e}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if old:
        backup = path.with_name(f"settings.json.bak-vault-brain-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, backup)
        print("Backed up your settings to", backup)
    path.write_text(new, "utf-8")
    print("Claude Code hooks", "added to" if add else "removed from", path)


def server_command(vault):
    python = Path(sys.executable)
    if os.name == "nt" and (python.parent / "pythonw.exe").exists():
        python = python.parent / "pythonw.exe"  # no console window
    return [str(python), str(HERE / "server.py"), str(vault)]


def desktop_quote(arg):
    for ch in ("\\", '"', "`", "$"):
        arg = arg.replace(ch, "\\" + ch)
    return '"' + arg.replace("\\", "\\\\").replace("%", "%%") + '"'


def autostart(vault):
    """Add the login item for `vault`, or remove it when vault is None."""
    if sys.platform == "darwin":
        path = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
        if path.exists():
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        if vault:
            path.parent.mkdir(parents=True, exist_ok=True)
            log = str(Path.home() / "Library/Logs/vault-brain.log")
            path.write_bytes(plistlib.dumps({"Label": LABEL, "ProgramArguments": server_command(vault),
                "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": log, "StandardErrorPath": log}))
        else:
            path.unlink(missing_ok=True)
    elif os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as key:
            if vault:
                winreg.SetValueEx(key, "VaultBrain", 0, winreg.REG_SZ,
                                  subprocess.list2cmdline(server_command(vault)))
            else:
                try:
                    winreg.DeleteValue(key, "VaultBrain")
                except FileNotFoundError:
                    pass
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        path = base / "autostart/vault-brain.desktop"
        if vault:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("[Desktop Entry]\nType=Application\nName=Vault Brain\nExec="
                            + " ".join(map(desktop_quote, server_command(vault))) + "\n", "utf-8")
        else:
            path.unlink(missing_ok=True)
    print("Start at login:", "on" if vault else "off")


def running():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", 8765)) == 0


def start(vault, at_login):
    if sys.platform == "darwin" and at_login:
        plist = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], check=True)
    else:
        extra = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
                 if os.name == "nt" else {"start_new_session": True})
        subprocess.Popen(server_command(vault), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
    for _ in range(40):
        if running():
            print("Running at", URL)
            return webbrowser.open(URL)
        time.sleep(0.25)
    sys.exit(f"The server did not start. Run this to see why:\n  {sys.executable} server.py \"{vault}\"")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("vault", nargs="?", help="your Obsidian vault folder")
    for flag in ("--uninstall", "--no-hooks", "--no-autostart", "--no-start"):
        parser.add_argument(flag, action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 9):
        sys.exit("Vault Brain needs Python 3.9 or newer.")
    if args.uninstall:
        if not args.no_hooks:
            set_hooks(False)
        if not args.no_autostart:
            autostart(None)
        print("Removed. A server that is still running stops when you log out or end its process.")
        return
    vault = Path(args.vault).expanduser().resolve() if args.vault else None
    if not vault or not vault.is_dir():
        parser.error("give the path to your vault folder")
    if not args.no_hooks:
        set_hooks(True, vault)
    if not args.no_autostart:
        autostart(vault)  # on macOS this also stops an earlier copy started at login
    if not args.no_start:
        time.sleep(1)
        if running():
            sys.exit("Something is already using port 8765. Stop it, then run this again.")
        start(vault, not args.no_autostart)


if __name__ == "__main__":
    main()
