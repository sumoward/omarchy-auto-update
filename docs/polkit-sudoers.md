# Unattended Privilege Setup (Optional)

By default, `omarchy-auto-update` runs in **`notify-only`** mode, which requires **no root privileges** and never modifies your system.

If you opt into **`download-only`** (pre-downloading packages) or **`auto-apply`** (unattended `omarchy-update` runs with optional pre-update Snapper/Btrfs snapshots), grant least-privilege access to only the specific commands needed.

## Option 1: Least-Privilege `sudoers.d` Rule

Generate the exact snippet for your user:

```sh
omarchy-auto-update print-sudoers
```

Install and validate it with `visudo`:

```sh
sudo visudo -f /etc/sudoers.d/omarchy-auto-update
```

Example rule (replace `YOUR_USER`):

```sudoers
# Pre-download packages without touching the system pacman sync DB (download-only mode)
# Requires pacman-contrib (`checkupdates -d`); uses a root-owned DB path under /run instead of /tmp.
YOUR_USER ALL=(root) NOPASSWD: /usr/bin/env CHECKUPDATES_DB=/run/omarchy-auto-update-checkup-db /usr/bin/checkupdates -d

# Optional: create pre-update Snapper snapshot before auto-apply
YOUR_USER ALL=(root) NOPASSWD: /usr/bin/snapper create --type pre --cleanup-algorithm number --print-number --description omarchy-auto-update

# Optional: only if opting into unattended auto-apply mode
# YOUR_USER ALL=(root) NOPASSWD: /usr/local/bin/omarchy-update --noconfirm
```

Always set `pre_snapshot=true` before enabling `auto-apply`:

```sh
omarchy-auto-update config set pre_snapshot true
omarchy-auto-update config set mode auto-apply
```

## Option 2: Polkit Rule (For GUI / `pkexec` Wrappers)

If you invoke a privileged helper through `pkexec` instead of `sudo -n`, add a dedicated Polkit rule under `/etc/polkit-1/rules.d/49-omarchy-auto-update.rules` scoped strictly to your `wheel` group and the exact action ID you register. Keep `notify-only` or `download-only` as your daily driver unless you specifically want unattended upgrades.
