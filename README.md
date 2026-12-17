# Omarchy Auto Update

[![CI](https://github.com/sumoward/omarchy-auto-update/actions/workflows/ci.yml/badge.svg)](https://github.com/sumoward/omarchy-auto-update/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-1f7a4c.svg)](LICENSE)
[![Omarchy](https://img.shields.io/badge/Omarchy-Quattro%204.5%2B-2b6777.svg)](https://omarchy.org)

Opt-in scheduled and safety-guarded `omarchy-update` plugin for Omarchy Quattro. Includes a native Quickshell top bar widget with an interactive popup panel, a zero-dependency `omarchy-auto-update` CLI, a systemd user timer generator, and structured JSONL run logging.

![Preview](preview.png)

## Why

Running system updates unattended on a laptop or metered hotspot is risky, while forgetting to update for weeks creates huge upgrade diffs. **Omarchy Auto Update** gives you predictable, opt-in update scheduling with built-in guardrails:

- **Three explicit modes**:
  - `notify-only` *(default)* — checks for pending updates and sends a desktop notification; zero root privileges required.
  - `download-only` — pre-downloads pending packages without touching the system pacman sync database (see [docs/polkit-sudoers.md](docs/polkit-sudoers.md); if upgrading from an earlier sudoers setup, revoke the old `/usr/bin/checkupdates --download` grant with `visudo` first) so your next manual `omarchy-update` is instant.
  - `auto-apply` — opt-in unattended `omarchy-update` run with optional pre-update Snapper/Btrfs snapshot creation and a least-privilege [polkit/sudoers setup guide](docs/polkit-sudoers.md).
- **Safety guards evaluated before every run**:
  - **Battery guard** — skips when discharging on battery power (checks `/sys/class/power_supply`).
  - **Metered network guard** — skips when NetworkManager marks the active connection as `METERED` (`yes` or `yes (guessed)`).
  - **Free disk space guard** — requires a configurable minimum free GB threshold on `/` (default `5.0 GB`).
  - **Optional pre-update snapshot** — creates a read-only Btrfs or Snapper `pre` snapshot before `auto-apply` and aborts if snapshot creation fails.
- **Bar widget + popup panel** — shows schedule status (`Enabled`/`Paused`), last run status & timestamp, next scheduled run, pending update count, quick toggles (Pause/Resume, Notify-only vs Download-only, Battery guard, Metered guard), **Run Now**, and a recent run log viewer.
- **Clean JSONL run history** — every run is appended to `$XDG_STATE_HOME/omarchy-auto-update/history.jsonl`.

## Installation

### Omarchy Quattro Marketplace / Plugin Manager

```sh
omarchy plugin add https://github.com/sumoward/omarchy-auto-update
```

To remove the plugin:

```sh
omarchy plugin remove sumoward.auto-update
```

### Local checkout (installs both CLI in `~/.local/bin` and Quattro plugin)

```sh
git clone https://github.com/sumoward/omarchy-auto-update.git
cd omarchy-auto-update
./install.sh
```

Enable the scheduled systemd user timer (defaults to daily at `03:30` with a 15-minute randomized delay):

```sh
omarchy-auto-update timer install --enable
```

To uninstall from a local checkout:

```sh
./uninstall.sh
```

## Widget & Keybindings

### Bar Widget Mouse Actions

| Action | Mouse |
| --- | --- |
| Open / close popup panel | Left click |
| Pause / resume schedule | Right click |
| Run guarded check now | Middle click |

### Optional Hyprland Keybindings

Add to `~/.config/hypr/bindings.lua` (Omarchy Quattro):

```lua
o.bind("SUPER + CTRL + SHIFT + U", "Run Auto Update Check", "~/.local/bin/omarchy-auto-update run")
o.bind("SUPER + CTRL + SHIFT + ALT + U", "Toggle Auto Update Pause", "~/.local/bin/omarchy-auto-update toggle pause")
```

Then run `hyprctl reload`.

## Configuration

Configuration is stored in `$XDG_CONFIG_HOME/omarchy/auto-update.json` (defaults to `~/.config/omarchy/auto-update.json`):

```json
{
  "enabled": true,
  "mode": "notify-only",
  "schedule": "*-*-* 03:30:00",
  "randomized_delay": "15m",
  "guard_battery": true,
  "guard_metered": true,
  "min_free_gb": 5.0,
  "pre_snapshot": false,
  "snapshot_tool": "auto",
  "snapshot_root": "/",
  "snapshot_dir": "/.snapshots",
  "notify": true
}
```

Update any option from the CLI:

```sh
omarchy-auto-update config show
omarchy-auto-update config set mode download-only
omarchy-auto-update config set min_free_gb 10
omarchy-auto-update config set pre_snapshot true
omarchy-auto-update timer install --on-calendar "Sun *-*-* 04:00:00" --enable
```

## CLI Commands

| Command | Description |
| --- | --- |
| `omarchy-auto-update status [--json]` | Show schedule state, mode, pending count, guards, next run, and recent history |
| `omarchy-auto-update check [--json]` | Evaluate all safety guards and check pending updates without applying |
| `omarchy-auto-update run [--mode MODE] [--dry-run] [--force] [--json]` | Execute a guarded update run and log to `history.jsonl` |
| `omarchy-auto-update pause` / `resume` | Pause or resume scheduled runs |
| `omarchy-auto-update toggle <pause\|battery\|metered\|snapshot\|mode>` | Toggle a guard, pause state, or switch between `notify-only` and `download-only` |
| `omarchy-auto-update history [--limit N] [--json]` | Inspect recent run records from `$XDG_STATE_HOME/omarchy-auto-update/history.jsonl` |
| `omarchy-auto-update timer <install\|enable\|disable\|status\|uninstall>` | Generate and manage `$XDG_CONFIG_HOME/systemd/user/omarchy-auto-update.{service,timer}` |
| `omarchy-auto-update print-sudoers` | Print least-privilege `sudoers.d` snippet for `download-only` / `auto-apply` |

## External Dependencies

- **Required:** Python 3.10+ (standard library only), Omarchy Quattro (Quickshell / Qt 6.12+) for the bar widget.
- **Update detection & pre-download:** `checkupdates` (from `pacman-contrib`, required for `download-only` and recommended for `notify-only`) or `pacman`.
- **Scheduling:** `systemd` user session (`systemctl --user`).
- **Optional guards & features:**
  - `nmcli` (NetworkManager) for metered connection detection.
  - `omarchy-notification-send` or `notify-send` for desktop notifications.
  - `snapper` or `btrfs-progs` for optional pre-update snapshots.
  - `sudo` / `polkit` only if opting into `download-only` or `auto-apply` (see [docs/polkit-sudoers.md](docs/polkit-sudoers.md)).

## Development

Run lint and tests:

```sh
make check
```

## Documentation

- [Wiki seed pages](wiki/Home.md), including [AI Lessons Learned](wiki/AI-Lessons-Learned.md) — to be published to the GitHub wiki
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)

## License

MIT — see [LICENSE](LICENSE).

## Styling

Financial Times look and feel: salmon paper (`#fff1e5`), dark ink (`#33302e`), claret (`#990f3d`) and teal (`#0d7680`) accents, clean rules and serif display headings. Status colours for warnings/errors are retained. Preview images may need recapture on Omarchy to reflect the current styling.
