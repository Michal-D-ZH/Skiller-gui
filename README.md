# Skiller GUI

<p align="center">
  <img src="data/icons/sh.skills.Skiller.svg" width="128" height="128" alt="Skiller icon">
</p>

<p align="center">
  A native GNOME desktop app for managing AI agent skills from the <a href="https://skills.sh">skills.sh</a> ecosystem.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/GTK-4-blue" alt="GTK4">
  <img src="https://img.shields.io/badge/libadwaita-1-blue" alt="libadwaita">
  <img src="https://img.shields.io/badge/python-3.11+-yellow" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
</p>

---

Skiller GUI is a GTK4/libadwaita frontend for [skiller](https://github.com/jirka8/skiller), the terminal skills manager. It calls the Node.js `skiller` CLI in `--json` mode as a subprocess and presents the results in a native GNOME interface.

## Features

| Tab | What it does |
|-----|-------------|
| **Installed** | View all installed skills with metadata, scope, agents. Expand any row for details. |
| **Browse** | Search the skills.sh registry and install skills with scope/agent selection. |
| **Dashboard** | Overview of skill counts, detected agents, and recent activity. |

**Per-skill actions** (in the Installed tab expander):

- **Update** — update a single skill to its latest version
- **Deactivate** — temporarily disable without uninstalling (reactivate later)
- **Move** — change scope (global/project) or target agents
- **Remove** — permanently uninstall

**Menu actions:**

- Check for Updates
- Update All Skills
- System Info (Node.js version, paths, detected agents)

## Architecture

```
┌────────────────────┐     subprocess      ┌──────────────────┐
│  skiller-gui.py    │ ── --json ───────► │  skiller (Node)  │
│  (Python/GTK4/Adw) │ ◄── JSON stdout ── │  dist/index.js   │
└────────────────────┘                     └──────────────────┘
```

The GUI is a single Python file. All business logic lives in the Node.js skiller CLI — the GUI only handles presentation and calls `skiller --json <command>`.

## Requirements

- **Python 3.11+** with PyGObject
- **GTK 4** and **libadwaita 1**
- **Node.js 18+** (for the skiller CLI backend)
- **skiller** CLI installed and in PATH

### Install dependencies

**Fedora / RHEL:**
```bash
sudo dnf install python3-gobject gtk4 libadwaita
```

**Ubuntu / Debian:**
```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

**Arch:**
```bash
sudo pacman -S python-gobject gtk4 libadwaita
```

## Installation

### Quick install (user-local)

```bash
git clone https://github.com/Michal-D-ZH/skiller-gui.git
cd skiller-gui
./install.sh
```

This installs to `~/.local/bin` and `~/.local/share`. Make sure `~/.local/bin` is in your `PATH`.

### Manual install

```bash
# Copy the script
cp skiller-gui.py ~/.local/bin/skiller-gui.py

# Create a launcher
cat > ~/.local/bin/skiller-gui << 'EOF'
#!/bin/sh
exec python3 ~/.local/bin/skiller-gui.py "$@"
EOF
chmod +x ~/.local/bin/skiller-gui

# Desktop entry
cp data/sh.skills.Skiller.desktop ~/.local/share/applications/
cp data/icons/sh.skills.Skiller.svg ~/.local/share/icons/hicolor/scalable/apps/

# Refresh caches
gtk-update-icon-cache -f -t ~/.local/share/icons/hicolor/
update-desktop-database ~/.local/share/applications/
```

### Set skiller path (optional)

By default the GUI looks for `../skiller/dist/index.js` relative to itself. Override with:

```bash
export SKILLER_BIN=/path/to/skiller/dist/index.js
```

## Usage

Launch from terminal:
```bash
skiller-gui
```

Or find **Skiller** in GNOME Activities / application menu.

## JSON API

The GUI communicates with skiller via `skiller --json <command>`. Available commands:

| Command | Description |
|---------|-------------|
| `skiller --json list` | List all installed skills |
| `skiller --json search <query>` | Search skills.sh registry |
| `skiller --json agents` | List detected AI agents |
| `skiller --json install <source> --scope <s> --agents <a,b>` | Install a skill |
| `skiller --json remove <name>` | Remove a skill |
| `skiller --json update [name]` | Update skills (all or specific) |
| `skiller --json check` | Check for available updates |
| `skiller --json deactivate <name>` | Temporarily disable a skill |
| `skiller --json reactivate <name>` | Re-enable a disabled skill |
| `skiller --json disabled` | List deactivated skills |
| `skiller --json move <name> --scope <s> --agents <a,b>` | Change scope or agents |
| `skiller --json dashboard` | Get stats and overview data |
| `skiller --json info` | System info and diagnostics |
| `skiller --json version` | Show version |

All responses follow the format:
```json
{ "ok": true, "data": { ... } }
{ "ok": false, "error": "message" }
```

## License

[MIT](LICENSE)
