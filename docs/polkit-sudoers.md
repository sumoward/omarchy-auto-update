# Unattended Privilege Setup (Optional)

By default, `omarchy-auto-update` runs in **`notify-only`** mode, which requires **no root privileges** and never modifies your system.

If you opt into **`download-only`** (pre-downloading packages) or **`auto-apply`** (unattended `omarchy-update` runs with optional pre-update Snapper/Btrfs snapshots), grant least-privilege access to only the specific commands needed.

## Upgrading from an Earlier Sudoers Setup

Earlier versions of this guide and `omarchy-auto-update print-sudoers` instructed users to grant passwordless sudo to `/usr/bin/checkupdates --download` (or `pacman -Syuw`). A normal plugin upgrade does **not** edit `/etc/sudoers.d/`, so that administrator-managed grant remains active until you revoke it.

Before enabling unattended downloads through `/usr/local/libexec/omarchy-auto-update-download`, remove any previous `/usr/bin/checkupdates` (or `pacman -Syuw`) line with `visudo`:

```sh
sudo visudo -f /etc/sudoers.d/omarchy-auto-update
```

Delete the old `checkupdates` rule, replace it with the least-privilege helper rule below, save, and confirm the old grant is gone:

```sh
sudo -l
```

Verify that `/usr/bin/checkupdates` is no longer listed in your `sudo -l` output before enabling `download-only` mode.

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
# Update checks run unprivileged via checkupdates with a private 0700 CHECKUPDATES_DB.
# Do NOT grant passwordless sudo to /usr/bin/checkupdates.
#
# For unattended download-only mode, install the root-owned helper first:
#   sudo install -o root -g root -m 0755 scripts/omarchy-auto-update-download /usr/local/libexec/omarchy-auto-update-download
YOUR_USER ALL=(root) NOPASSWD: /usr/local/libexec/omarchy-auto-update-download

# Optional: create pre-update Snapper snapshot before auto-apply
YOUR_USER ALL=(root) NOPASSWD: /usr/bin/snapper create --type pre --cleanup-algorithm number --print-number --description omarchy-auto-update

# Optional: only if opting into unattended auto-apply mode
# YOUR_USER ALL=(root) NOPASSWD: /usr/local/bin/omarchy-update --noconfirm
```

`omarchy-auto-update` always keeps `checkupdates` unprivileged with a private `0700` `CHECKUPDATES_DB` under `$XDG_STATE_HOME/omarchy-auto-update/checkupdates-db` (never under shared `/tmp`). For unattended `download-only`, the root-owned `/usr/local/libexec/omarchy-auto-update-download` helper accepts no arguments, creates an ephemeral root-owned `0700` scratch database under `/run`, and pre-downloads pending packages into `/var/cache/pacman/pkg` without touching `/var/lib/pacman/sync`.

Always set `pre_snapshot=true` before enabling `auto-apply`:

```sh
omarchy-auto-update config set pre_snapshot true
omarchy-auto-update config set mode auto-apply
```

## Option 2: Polkit Rule (For GUI / `pkexec` Wrappers)

If you invoke a privileged helper through `pkexec` instead of `sudo -n`, add a dedicated Polkit rule under `/etc/polkit-1/rules.d/49-omarchy-auto-update.rules` scoped strictly to your `wheel` group and the exact action ID you register. Keep `notify-only` or `download-only` as your daily driver unless you specifically want unattended upgrades.
