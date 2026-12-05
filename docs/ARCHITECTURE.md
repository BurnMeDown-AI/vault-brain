# How Vault Brain works

## Pieces

| File | Job |
|---|---|
| `server.py` | Local web server on `127.0.0.1:8765`. Scans the vault, serves the pages, relays activity. |
| `hook.py` | Claude Code hook. Sends the event name, tool name, session id and the paths of Markdown files a tool used to `/touch`. Nothing else. |
| `lmstudio_agent.py` | Chat with a local LM Studio model that can search and read notes. Reports reads to `/touch`. |
| `install.py` | Adds the hooks, the login item and starts the server. `--uninstall` undoes it. |
| `index.html` | The page: neural view drawn directly with WebGL 2. Served at `/` (and `/v2`, for older links). |
| `wallpaper/` | Web wallpaper that waits for the server, then shows the page in wallpaper mode. |

## From notes to a graph

`server.py` reads every `*.md` file outside hidden folders. Each file is a node
(`name`, `path`, top-level `folder`). Each `[[wikilink]]` that resolves to another note, by file name
or by vault path, is an undirected link. `GET /graph` returns `{vault, nodes, links}`. A watcher
rescans every 3 seconds and sends `{"reload": true}` only when notes or links changed.

## Activity events

`POST /touch` accepts JSON from the hook or another agent, only from `127.0.0.1` with no browser
`Origin` header. The server turns it into two kinds of messages on `GET /events` (server-sent events):

| Message | Meaning |
|---|---|
| `{"agent", "activity"}` | What an agent is doing: `SEARCH`, `READ`, `THINK`, `EDIT`, `RUN`, `ANSWER` (or any short text from another agent). No note. |
| `{"i", "agent", "write", "kind"}` | The agent touched note number `i` of `/graph`. `kind` is `read`, `edit` or `write` (`write` is true for edits and writes, for older clients). |
| `{"reload": true}` | Notes or links changed; fetch `/graph` again. |

Prompts, note contents and tool output are never sent. The hook finds the notes a tool used and sends only
their paths, at most 60 per event: the tool's own path arguments, and every `.md` in its input, output and
the prompt (`@` mentions). For each `.md` it tries the text before it from each place a path may begin,
longest first, relative to the session's folder (and any folder a shell command `cd`s into) and to the vault
(the installer passes it), and keeps the first that is a real file. So spaces, quotes, escaped spaces, `./`,
`~`, grep's `file:line:` and connectors' vault-relative or JSON-escaped paths all resolve, and nothing but
real paths is sent. For Read, Edit and Write only the file they name counts, and a path right after `(`,
`[` or `<` (a Markdown link inside a note's text) is not a read. The server lights the paths that are notes in
the vault, ignoring letter case on macOS and Windows. Older hooks that post the whole event still work: the
server runs the same search on it.

## Safe places to extend

- **A new agent**: post `{"agent": "Name", "path": "/abs/note.md", "action": "read"|"write"}` or
  `{"agent": "Name", "activity": "SEARCH"}` to `/touch`, the way `lmstudio_agent.py` does. The page
  shows any agent name with its own color. Only claim support once its events have been seen working.
- **A new page**: read `/graph` and `/events`; add it to the page table in `server.py`.

## Renderer

Everything is drawn on the graphics chip. Node positions live in a float texture, so links, beads,
dendrites and impulses all look up the same positions; switching layouts blends two textures.

- **Layout**: link communities (label propagation over real wikilinks), a force layout that keeps
  linked notes together, then a shape: brain, sphere, galaxy or plain network. The seven formed
  shapes (hollow orb, holo core, helix, cube, torus, tree, flat) are point sets; each note takes
  the nearest free spot to its layout position, from an even spread of spots over the form, so linked
  notes stay near each other. The tree gives each top-level folder its own limb. Computed once per
  graph or layout change, not every frame. Nodes drift slightly in the shader only.
- **Galaxy**: the most-linked notes form a warm bulge; each cluster takes its own stretch of one of two
  logarithmic spiral arms, so linked notes stay together. Decorative stars trace the same arms, two faint
  secondary arms and the disk. Long fibres fade at rest so they do not wash out the arms; impulses on them
  stay bright.
- **Brain**: the first version's brain: a side profile with a half-width at each point. Notes stay inside it;
  the decorative points trace its folds, fissures, cerebellum and stem.
- **Look**: glass-like somas with a glowing nucleus, short dendrites, links drawn as thin lines plus
  beads, an HDR scene with bloom, depth of field and a vignette. Decorative particles (the brain
  shell and dust) never light up.
- **Activity**: a touch sends a bolt from the core to the note, which lights when the bolt lands a
  fifth of a second later (read: agent color, edit: amber, write: orange). Impulses
  then travel only along that note's real links, up to three hops, fainter at each hop. Edits and
  writes leave a slow amber ember.
- **Core**: the light that shows an AI is working. Every Claude Code session shares one name, so the
  server passes on an answer only when no other session is still working. In the brain the brainstem itself glows, and in the
  tree the roots and trunk do: extra points fill them, drawn only while lit, with bands of light
  running up and a wave for each event. The other shapes get a glowing orb at their centre, which moves slowly and breathes about every six seconds; each event swells it gently over about a second instead of flashing. An agent
  counts as working from its first event until it answers (Claude Code's Stop). If it goes quiet
  without answering, the light stays for a minute, then fades out over four minutes, so a stopped or
  crashed session cannot keep it lit. Bolts start from the core, and its light falls on nearby notes
  and fibres. The orb's rings, the light rays and the drifting particles are decoration. At rest none
  of it is drawn.
- **Events vs drawing**: events update plain arrays and the history panel; the draw loop only reads
  them, at 30 frames per second (60 on High) and about 12 when nothing moves (a lit core counts as
  moving).
