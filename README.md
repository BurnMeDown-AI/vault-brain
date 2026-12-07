# Vault Brain

[![test](https://github.com/BurnMeDown-AI/vault-brain/actions/workflows/test.yml/badge.svg)](https://github.com/BurnMeDown-AI/vault-brain/actions/workflows/test.yml)

**Watch your AI think through your notes.** Vault Brain shows your [Obsidian](https://obsidian.md)
vault as a living 3D neural network: notes light up, and impulses run along their real links, as
Claude Code (or a local LM Studio model) reads and edits them. Use it in a browser tab or as a live desktop wallpaper.

In short: an animated Obsidian graph view that shows what your AI agent is reading and editing, live.

**[Try the demo in your browser](https://burnmedown-ai.github.io/vault-brain/)** (made-up data)

[![A sample vault as a 3D brain: the brainstem lights up while AIs read and edit notes, bolts fly to each note, then the Shape menu switches to Galaxy and the glow fades when they finish](docs/demo.gif)](https://burnmedown-ai.github.io/vault-brain/)

*A made-up sample vault. The AI activity is scripted but goes through the same events the Claude Code hook sends.
Blue is Claude Code, purple is LM Studio, amber is an edit; impulses travel only along real links,
and the glow lasts only while an AI works.*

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

Notes are glowing cells, real links are fine fibres, and when an AI reads, edits or writes a note an
impulse travels along that note's real links (agent color for reads, amber for edits, orange for writes).

While any AI is working, the shape lights up from within: the brain's brainstem glows, the tree's
roots and trunk fill with light, and the other shapes get a glowing core at their centre. The light
takes the working agent's color, and a bolt flies from it to each note the AI touches. When every AI
has answered (or gone 5 minutes without an event), it fades out and the view is as calm as before.

- **Shape** menu at the top: 3D brain, sphere, spiral galaxy, network, or a formed shape (hollow orb, holo
  core, DNA helix, cube, torus ring, a tree with one limb per top-level folder, flat network).
- Drag to rotate; scroll or pinch to zoom (the camera never zooms by itself).
- Click a note for its details, Focus, and Open in Obsidian (the vault name must match the folder name).
- The settings button (top right) has glow, particles, depth of field, intensity, quality, auto rotate and labels.
- A note lights up whenever a Claude Code session uses it: reads, edits or writes it, opens it in a
  shell command, finds it in a search, gets it through an Obsidian connector or a subagent, or has it
  attached with `@`. Up to 60 notes per action. Clusters come from your links.
- What cannot light: sessions that are not Claude Code on this computer (claude.ai chats, cloud
  sessions, other machines), a plain list of file names (`ls`), and a note the AI only names in its
  reply. Sessions that were open before you installed may need a restart. The shell and dust particles are decoration that never lights up; the glow and its light
  rays only show that an AI is working, not what it does.
- Needs WebGL 2 (any current browser). How it works: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Desktop wallpaper (optional)

The `wallpaper` folder is a web wallpaper that shows the running viewer, drawn on the graphics chip.

| System | App | Status |
|---|---|---|
| macOS | WallpaperMachine: copy the `wallpaper` folder into `~/Library/Application Support/WallpaperMachine/Library/`, then restart the app | Tested on an Apple Silicon laptop |
| Windows | Wallpaper Engine or Lively Wallpaper: import `wallpaper/index.html` | Not tested |
| Linux | Any app that can show a local web page as wallpaper | Not tested |

It uses noticeable processor and battery power.

## LM Studio (optional)

Load a model that supports tools, start LM Studio's local server, then run
`python3 lmstudio_agent.py "/path/to/your/vault"`. The model can search and read notes, not change them.

## Record and replay (optional)

To show Vault Brain to others without real AI work, record what it shows and play it back later:

```bash
python3 replay.py record demo.jsonl          # until Ctrl+C
python3 replay.py play demo.jsonl --speed 4  # to the running server
```

Pauses longer than 8 seconds are shortened (`--skip`). A recording keeps note paths relative to the vault and
holds your note titles, so keep it private. Notes light on playback only if they exist in the vault being watched.

A ready-made demo of an AI board meeting (about 90 seconds, a made-up vault) runs on a second server, away
from your own vault:

```bash
VAULT_BRAIN_PORT=8766 python3 server.py "demo/Demo Vault"   # then open http://127.0.0.1:8766/
python3 replay.py play demo/board-meeting.jsonl --port 8766
```

`demo/design-meeting.jsonl` (about 2¾ minutes) shows a graphic design committee drawing five posters, then the
board picking one, with a sidebar to clarify a detail.

## Privacy and security

- The server listens on `127.0.0.1` only, checks the `Host` header, and rejects browser cross-site posts.
- The hook sends only the event name, tool name, Claude Code's random session id and the paths of Markdown files a tool used. Prompts and file contents are not sent.
- Note names and links (not contents) are available to any program or user on this computer through
  the local port. Do not use it on a shared machine if note names are private.
- Do not expose port 8765 to a network. There is no login.
- To watch from your phone over [Tailscale](https://tailscale.com), run `tailscale serve --bg 8765` and put the
  name it prints (for example `mac.tailnet.ts.net`) in a file `view-hosts.txt` next to `server.py`, then restart
  the server. Devices on your tailnet can then view (the page, note names and links, and meeting minutes), but only
  this computer can post activity. Keep it `tailnet only`: never use `tailscale funnel`.

## Tests

`python3 test.py` (runs on macOS, Windows and Linux in GitHub Actions). The login items have not
been tried on a real Windows or Linux desktop; please report problems in Issues.
