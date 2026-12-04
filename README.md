# Vault Brain

[![test](https://github.com/BurnMeDown-AI/vault-brain/actions/workflows/test.yml/badge.svg)](https://github.com/BurnMeDown-AI/vault-brain/actions/workflows/test.yml)

**Watch your AI think through your notes.** Vault Brain is a live 3D view of your
[Obsidian](https://obsidian.md) vault: notes light up as Claude Code (or a local LM Studio model)
reads and edits them. Use it in a browser tab or as a live desktop wallpaper.

**[Try the demo in your browser](https://burnmedown-ai.github.io/vault-brain/)** (made-up data)

[![Notes lighting up in a sample vault as AIs read and edit them](docs/demo.gif)](https://burnmedown-ai.github.io/vault-brain/)

*A made-up sample vault with scripted AI activity. Blue is Claude Code, purple is LM Studio.*

Everything runs on your computer. No accounts, no packages to install, nothing sent to the internet.

## Requirements

- Python 3.9 or newer
- A recent [Claude Code](https://code.claude.com) (for live activity; tested alongside 2.1.332)
- A folder of Markdown notes with `[[wikilinks]]`

## Install

Download or clone this repository somewhere you will keep it, open a terminal in that folder, then:

| System | Command |
|---|---|
| macOS, Linux | `python3 install.py "/path/to/your/vault"` |
| Windows | `py install.py "C:\path\to\your\vault"` |

This adds four hooks to your Claude Code settings (a backup is made first, other settings are kept),
starts the viewer when you log in, and opens <http://127.0.0.1:8765>. Then start a new Claude Code
session and ask it to read a few notes.

If you move this folder, run the install command again.

To only try it, without changing anything: `python3 server.py "/path/to/your/vault"`.
Opening `index.html` by itself shows demo data.

## Uninstall

`python3 install.py --uninstall` (Windows: `py install.py --uninstall`)

## Using it

- Ten views, plus colors, under **Settings**. Move the mouse to show the button.
- Drag to rotate, scroll to zoom, press `f` to toggle the decorative points.
- Click a note to open it in Obsidian (the vault name must match the folder name).
- Only Claude Code's own file reads, edits and writes light up a note. Searches, shell commands and
  other connectors do not.

## Desktop wallpaper (optional)

The `wallpaper` folder is a web wallpaper that shows the running viewer, drawn on the graphics chip.

| System | App | Status |
|---|---|---|
| macOS | WallpaperMachine: copy the `wallpaper` folder into `~/Library/Application Support/WallpaperMachine/Library/`, then restart the app | Tested on an Apple Silicon laptop |
| Windows | Wallpaper Engine or Lively Wallpaper: import `wallpaper/index.html` | Not tested |
| Linux | Any app that can show a local web page as wallpaper | Not tested |

It uses noticeable processor and battery power. Some views look faint on a high-resolution screen.

## LM Studio (optional)

Load a model that supports tools, start LM Studio's local server, then run
`python3 lmstudio_agent.py "/path/to/your/vault"`. The model can search and read notes, not change them.

## Privacy and security

- The server listens on `127.0.0.1` only, checks the `Host` header, and rejects browser cross-site posts.
- The hook sends only the event name, tool name and file path. Prompts and file contents are not sent.
- Note names and links (not contents) are available to any program or user on this computer through
  the local port. Do not use it on a shared machine if note names are private.
- Do not expose port 8765 to a network. There is no login.

## Tests

`python3 test.py` (runs on macOS, Windows and Linux in GitHub Actions). The login items have not
been tried on a real Windows or Linux desktop; please report problems in Issues.
