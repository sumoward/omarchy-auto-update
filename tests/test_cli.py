import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI = str(REPO_ROOT / "omarchy-auto-update")


class AutoUpdateCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config_home = self.root / "config"
        self.state_home = self.root / "state"
        self.power_dir = self.root / "power_supply"
        self.power_dir.mkdir(parents=True, exist_ok=True)
        self.scripts_dir = self.root / "bin"
        self.scripts_dir.mkdir(parents=True, exist_ok=True)

        # Default fake AC online supply
        ac = self.power_dir / "AC0"
        ac.mkdir()
        (ac / "type").write_text("Mains\n", encoding="utf-8")
        (ac / "online").write_text("1\n", encoding="utf-8")

        self.base_env = os.environ.copy()
        self.base_env.update(
            {
                "XDG_CONFIG_HOME": str(self.config_home),
                "XDG_STATE_HOME": str(self.state_home),
                "OMARCHY_AUTO_UPDATE_POWER_SUPPLY_DIR": str(self.power_dir),
                "OMARCHY_AUTO_UPDATE_FREE_GB": "42.5",
                "OMARCHY_AUTO_UPDATE_NO_NOTIFY": "1",
                "OMARCHY_AUTO_UPDATE_NO_SYSTEMCTL": "1",
                "OMARCHY_AUTO_UPDATE_NMCLI_CMD": self._make_script("nmcli_unmetered.sh", "echo 'GENERAL.METERED:no'\n"),
            }
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_script(self, name: str, body: str) -> str:
        path = self.scripts_dir / name
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def _run_cli(self, *args: str, env_overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        env = dict(self.base_env)
        if env_overrides:
            env.update(env_overrides)
        return subprocess.run(
            [sys.executable, CLI, *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_status_defaults_and_config_set(self) -> None:
        res = self._run_cli("status", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["enabled"])
        self.assertEqual(data["mode"], "notify-only")
        self.assertTrue(data["guards"]["battery"])
        self.assertTrue(data["guards"]["metered"])
        self.assertEqual(data["guards"]["min_free_gb"], 5.0)

        set_res = self._run_cli("config", "set", "min_free_gb", "12.5")
        self.assertEqual(set_res.returncode, 0, set_res.stderr)
        get_res = self._run_cli("config", "get", "min_free_gb")
        self.assertEqual(get_res.stdout.strip(), "12.5")

        bad_res = self._run_cli("config", "set", "mode", "invalid-mode")
        self.assertEqual(bad_res.returncode, 2)

    def test_toggles_and_pause_resume(self) -> None:
        self.assertEqual(self._run_cli("pause").returncode, 0)
        data = json.loads(self._run_cli("status", "--json").stdout)
        self.assertFalse(data["enabled"])

        self.assertEqual(self._run_cli("resume").returncode, 0)
        data = json.loads(self._run_cli("status", "--json").stdout)
        self.assertTrue(data["enabled"])

        self.assertEqual(self._run_cli("toggle", "battery").returncode, 0)
        self.assertEqual(self._run_cli("toggle", "metered").returncode, 0)
        self.assertEqual(self._run_cli("toggle", "mode").returncode, 0)
        data = json.loads(self._run_cli("status", "--json").stdout)
        self.assertFalse(data["guards"]["battery"])
        self.assertFalse(data["guards"]["metered"])
        self.assertEqual(data["mode"], "download-only")

    def test_battery_guard_skips_when_discharging(self) -> None:
        (self.power_dir / "AC0" / "online").write_text("0\n", encoding="utf-8")
        bat = self.power_dir / "BAT0"
        bat.mkdir()
        (bat / "type").write_text("Battery\n", encoding="utf-8")
        (bat / "status").write_text("Discharging\n", encoding="utf-8")

        check_cmd = self._make_script("check_2.sh", "printf 'pkg1 1->2\\npkg2 1->2\\n'\n")
        res = self._run_cli("run", "--json", env_overrides={"OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd})
        self.assertEqual(res.returncode, 0, res.stderr)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "skipped")
        self.assertIn("battery", entry["message"].lower())

        # --force bypasses battery guard
        forced = self._run_cli("run", "--force", "--json", env_overrides={"OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd})
        self.assertEqual(forced.returncode, 0, forced.stderr)
        forced_entry = json.loads(forced.stdout)
        self.assertEqual(forced_entry["status"], "updates_available")
        self.assertEqual(forced_entry["pending_count"], 2)

    def test_metered_guard_skips_on_metered_network(self) -> None:
        nmcli_metered = self._make_script("nmcli_metered.sh", "echo 'GENERAL.METERED:yes (guessed)'\n")
        check_cmd = self._make_script("check_1.sh", "printf 'linux 6.12->6.13\\n'\n")
        res = self._run_cli(
            "run",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_NMCLI_CMD": nmcli_metered,
                "OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd,
            },
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "skipped")
        self.assertIn("metered", entry["message"].lower())

    def test_disk_guard_skips_when_low_space(self) -> None:
        check_cmd = self._make_script("check_1.sh", "printf 'linux 6.12->6.13\\n'\n")
        res = self._run_cli(
            "run",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_FREE_GB": "2.1",
                "OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd,
            },
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "skipped")
        self.assertIn("disk space", entry["message"].lower())

    def test_download_only_and_auto_apply_with_snapshot(self) -> None:
        check_cmd = self._make_script("check_3.sh", "printf 'a 1->2\\nb 1->2\\nc 1->2\\n'\n")
        dl_cmd = self._make_script("dl_ok.sh", "exit 0\n")
        apply_cmd = self._make_script("apply_ok.sh", "exit 0\n")
        snap_ok = self._make_script("snap_ok.sh", "echo 42\n")
        snap_fail = self._make_script("snap_fail.sh", "echo 'permission denied' >&2; exit 1\n")

        # download-only
        res_dl = self._run_cli(
            "run",
            "--mode",
            "download-only",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd,
                "OMARCHY_AUTO_UPDATE_DOWNLOAD_CMD": dl_cmd,
            },
        )
        self.assertEqual(res_dl.returncode, 0, res_dl.stderr)
        self.assertEqual(json.loads(res_dl.stdout)["status"], "downloaded")

        # Enable pre_snapshot and test snapshot failure aborts auto-apply
        self.assertEqual(self._run_cli("config", "set", "pre_snapshot", "true").returncode, 0)
        res_abort = self._run_cli(
            "run",
            "--mode",
            "auto-apply",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd,
                "OMARCHY_AUTO_UPDATE_SNAPSHOT_CMD": snap_fail,
                "OMARCHY_AUTO_UPDATE_APPLY_CMD": apply_cmd,
            },
        )
        self.assertEqual(res_abort.returncode, 1)
        abort_entry = json.loads(res_abort.stdout)
        self.assertEqual(abort_entry["status"], "error")
        self.assertIn("Aborted auto-apply", abort_entry["message"])

        # Snapshot succeeds -> auto-apply succeeds
        res_apply = self._run_cli(
            "run",
            "--mode",
            "auto-apply",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_CHECK_CMD": check_cmd,
                "OMARCHY_AUTO_UPDATE_SNAPSHOT_CMD": snap_ok,
                "OMARCHY_AUTO_UPDATE_APPLY_CMD": apply_cmd,
            },
        )
        self.assertEqual(res_apply.returncode, 0, res_apply.stderr)
        apply_entry = json.loads(res_apply.stdout)
        self.assertEqual(apply_entry["status"], "applied")
        self.assertEqual(apply_entry["snapshot_id"], "42")
        self.assertEqual(apply_entry["pending_count"], 0)

        # Verify history.jsonl has all 3 valid JSONL entries
        hist_file = self.state_home / "omarchy-auto-update" / "history.jsonl"
        self.assertTrue(hist_file.is_file())
        lines = [json.loads(line) for line in hist_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(lines), 3)

        hist_res = self._run_cli("history", "--json", "--limit", "5")
        self.assertEqual(hist_res.returncode, 0)
        hist_entries = json.loads(hist_res.stdout)
        self.assertEqual(len(hist_entries), 3)
        self.assertEqual(hist_entries[0]["status"], "applied")

    def test_scheduled_run_skipped_when_paused(self) -> None:
        self.assertEqual(self._run_cli("pause").returncode, 0)
        res = self._run_cli("run", "--scheduled", "--json")
        self.assertEqual(res.returncode, 0)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "skipped")
        self.assertEqual(entry["message"], "Schedule is paused")

    def test_systemd_timer_generator(self) -> None:
        res = self._run_cli("timer", "install", "--on-calendar", "Sun *-*-* 04:00:00", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        service_path = Path(payload["service_path"])
        timer_path = Path(payload["timer_path"])
        self.assertTrue(service_path.is_file())
        self.assertTrue(timer_path.is_file())
        self.assertIn("run --scheduled", service_path.read_text(encoding="utf-8"))
        self.assertIn("OnCalendar=Sun *-*-* 04:00:00", timer_path.read_text(encoding="utf-8"))

        uninstall = self._run_cli("timer", "uninstall", "--json")
        self.assertEqual(uninstall.returncode, 0)
        self.assertFalse(service_path.exists())
        self.assertFalse(timer_path.exists())

    def test_print_sudoers(self) -> None:
        res = self._run_cli("print-sudoers")
        self.assertEqual(res.returncode, 0)
        self.assertIn(
            "NOPASSWD: /usr/bin/env CHECKUPDATES_DB=/run/omarchy-auto-update-checkup-db /usr/bin/checkupdates -d",
            res.stdout,
        )
        self.assertNotIn("pacman -Syuw", res.stdout)

    def test_download_only_uses_checkupdates_and_never_pacman_syuw(self) -> None:
        fake_bin = self.root / "fake-bin"
        fake_bin.mkdir()
        dl_log = self.root / "dl.log"
        checkupdates = fake_bin / "checkupdates"
        checkupdates.write_text(
            f"#!/bin/sh\necho \"$*\" >> {dl_log}\necho 'linux 6.12 -> 6.13'\nexit 0\n",
            encoding="utf-8",
        )
        checkupdates.chmod(0o755)

        # Remove custom overrides so default download-only path runs checkupdates -d.
        env = {
            "PATH": str(fake_bin),
            "OMARCHY_AUTO_UPDATE_CHECK_CMD": "",
            "OMARCHY_AUTO_UPDATE_DOWNLOAD_CMD": "",
        }
        res = self._run_cli("run", "--mode", "download-only", "--force", "--json", env_overrides=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "downloaded")
        log_lines = dl_log.read_text(encoding="utf-8").splitlines()
        self.assertIn("-d", log_lines)

    def test_timer_preserves_unmanaged_units_and_reports_systemctl_failure(self) -> None:
        unit_dir = self.config_home / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        timer_path = unit_dir / "omarchy-auto-update.timer"
        custom_text = "[Unit]\nDescription=User custom timer\n"
        timer_path.write_text(custom_text, encoding="utf-8")

        # Install, enable, and uninstall must all refuse to touch the unmanaged unit.
        for action in ("install", "enable", "uninstall"):
            res = self._run_cli("timer", action, "--json")
            self.assertEqual(res.returncode, 1, f"expected failure for {action}: {res.stdout}")
            self.assertEqual(timer_path.read_text(encoding="utf-8"), custom_text)

        # Clean up unmanaged file, install managed units, then verify systemctl failures are reported.
        timer_path.unlink()
        ok_install = self._run_cli("timer", "install", "--json")
        self.assertEqual(ok_install.returncode, 0, ok_install.stderr)

        fake_bin = self.root / "fail-systemctl-bin"
        fake_bin.mkdir()
        fake_systemctl = fake_bin / "systemctl"
        fake_systemctl.write_text(
            "#!/bin/sh\necho 'Failed to connect to user scope bus' >&2\nexit 1\n",
            encoding="utf-8",
        )
        fake_systemctl.chmod(0o755)

        fail_uninstall = self._run_cli(
            "timer",
            "uninstall",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_NO_SYSTEMCTL": "0",
                "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
            },
        )
        self.assertEqual(fail_uninstall.returncode, 1)
        payload = json.loads(fail_uninstall.stdout)
        self.assertFalse(payload["uninstalled"])
        self.assertTrue(any("disable failed" in e for e in payload["errors"]))
        self.assertTrue(any("daemon-reload failed" in e for e in payload["errors"]))

    def test_legacy_v1_timer_without_unit_line_is_recognized_for_upgrade_and_uninstall(self) -> None:
        unit_dir = self.config_home / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        service_path = unit_dir / "omarchy-auto-update.service"
        timer_path = unit_dir / "omarchy-auto-update.timer"
        # Untouched v1.0.0 generated units (no marker comment and no explicit Unit= in timer)
        service_path.write_text(
            "[Unit]\n"
            "Description=Omarchy Auto Update runner\n"
            "After=network-online.target\n"
            "Wants=network-online.target\n\n"
            "[Service]\n"
            "Type=oneshot\n"
            "ExecStart=/usr/local/bin/omarchy-auto-update run --scheduled\n"
            "Nice=10\n"
            "IOSchedulingClass=idle\n",
            encoding="utf-8",
        )
        timer_path.write_text(
            "[Unit]\n"
            "Description=Schedule Omarchy Auto Update checks\n\n"
            "[Timer]\n"
            "OnCalendar=Sun *-*-* 04:00:00\n"
            "RandomizedDelaySec=15m\n"
            "Persistent=true\n\n"
            "[Install]\n"
            "WantedBy=timers.target\n",
            encoding="utf-8",
        )

        # Upgrade install succeeds and adds the ownership marker
        reinstall = self._run_cli("timer", "install", "--json")
        self.assertEqual(reinstall.returncode, 0, reinstall.stderr)
        self.assertIn("# Managed by omarchy-auto-update", timer_path.read_text(encoding="utf-8"))

        # Uninstall succeeds cleanly
        uninstall = self._run_cli("timer", "uninstall", "--json")
        self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
        self.assertFalse(service_path.exists())
        self.assertFalse(timer_path.exists())

    def test_download_only_errors_without_checkupdates_even_when_pacman_qu_returns_zero(self) -> None:
        fake_bin = self.root / "no-checkupdates-bin"
        fake_bin.mkdir()
        fake_pacman = fake_bin / "pacman"
        # Simulate pacman -Qu returning 1 (no updates in stale local sync DB)
        fake_pacman.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        fake_pacman.chmod(0o755)

        res = self._run_cli(
            "run",
            "--mode",
            "download-only",
            "--json",
            env_overrides={
                "PATH": str(fake_bin),
                "OMARCHY_AUTO_UPDATE_CHECK_CMD": "",
                "OMARCHY_AUTO_UPDATE_DOWNLOAD_CMD": "",
            },
        )
        self.assertEqual(res.returncode, 1)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "error")
        self.assertIn("checkupdates", entry["message"])


if __name__ == "__main__":
    unittest.main()
