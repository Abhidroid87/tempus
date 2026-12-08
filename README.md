# Tempus

A self-hosted, local-first planning OS: constraint-solved schedules that domino-shift when plans change,
negotiated strategies (Draft → Confirm → Lock), honest pause/session feedback, and an Obsidian vault
as human-readable memory. Phase 1a is PC-only. Architecture and rules are in [AGENTS.md](AGENTS.md).

## Quick start (Ubuntu, RTX 3050)

```bash
# Docker Engine + compose plugin: https://docs.docker.com/engine/install/ubuntu/
sudo apt install git openssl curl && sudo usermod -aG docker "$USER"   # log out/in once
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl disable --now ollama.service    # Tempus runs Ollama on demand, as your user
# optional, focus tracking: unzip ActivityWatch to /opt/activitywatch (X11),
# plus awatcher on Wayland (GNOME also needs the "Focused Window D-Bus" extension)

git clone <this repo> ~/tempus && cd ~/tempus
./bin/tempus install        # .env + secrets, Ollama unit, vault at ~/Documents/Tempus, pulls models
$EDITOR config/anchors.yaml config/tempus.yaml   # your sleep/meals/piano times, fresh-mind window
tempus up
tempus seed                 # goals + anchors
tempus n8n-import           # nightly review 22:30, morning re-solve 06:30, vault ingest every 15 min
tempus test                 # full suite against a throwaway DB
tempus doctor               # end-to-end checks incl. a live qwen3 call and n8n -> API auth
tempus graph                # Obsidian Graph View colours (close the graph pane first)
tempus model qwen3.5:9b     # switch the planning model (pulls into Tempus's own Ollama)
tempus supabase setup       # optional phone relay: log in once in the browser, the rest is automatic
```

Note: Tempus runs its own Ollama on `172.30.0.1:11434`. A plain `ollama list` talks to the system
Ollama on `127.0.0.1:11434`, which has a separate model folder. Use `tempus model` instead.

Open n8n once at http://127.0.0.1:5678 to create the owner account. Open `~/Documents/Tempus` in Obsidian.

## Dashboard

```bash
tempus up && tempus ui      # http://127.0.0.1:8000 (set TEMPUS_API_PORT=8000 in .env if it still says 8765)
```

## Credits

The dashboard's look and several patterns are adapted from open-source projects (kept in `references/`):
[ActivityWatch aw-webui](https://github.com/ActivityWatch/aw-webui) (MPL-2.0): design tokens, period
navigation, top-apps bars and colour scheme; [super-productivity](https://github.com/johannesjo/super-productivity)
(MIT): task rows and the focus-mode progress ring. Built with vis-timeline, vis-network, uPlot and cmdk.

## Daily loop

```bash
tempus now                                   # current block + why, next three
tempus add "Client fix" 30 --tier 1 --deadline 2026-12-09T13:00   # domino replan, may preempt
tempus start 42 · tempus pause 42 · tempus done 42 --finished
tempus plan --file ~/notes/side-project.md   # negotiate; nothing is scheduled until you pick A/B
tempus down                                  # backup, unload models, stop everything, commit vault
```
