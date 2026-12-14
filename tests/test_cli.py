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
        service_text = service_path.read_text(encoding="utf-8")
        timer_text = timer_path.read_text(encoding="utf-8")
        self.assertTrue(service_text.startswith("# Managed-By: sumoward.auto-update\n"))
        self.assertTrue(timer_text.startswith("# Managed-By: sumoward.auto-update\n"))
        self.assertIn("run --scheduled", service_text)
        self.assertIn("OnCalendar=Sun *-*-* 04:00:00", timer_text)

        uninstall = self._run_cli("timer", "uninstall", "--json")
        self.assertEqual(uninstall.returncode, 0)
        self.assertFalse(service_path.exists())
        self.assertFalse(timer_path.exists())

    def test_print_sudoers(self) -> None:
        res = self._run_cli("print-sudoers")
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("NOPASSWD: /usr/bin/checkupdates", res.stdout)
        self.assertNotIn("pacman -Syuw", res.stdout)
        self.assertIn("visudo -f /etc/sudoers.d/omarchy-auto-update", res.stdout)
        self.assertIn("NOPASSWD: /usr/local/libexec/omarchy-auto-update-download", res.stdout)
        self.assertIn("NOPASSWD: /usr/bin/snapper create", res.stdout)
        guide = (REPO_ROOT / "docs" / "polkit-sudoers.md").read_text(encoding="utf-8")
        self.assertIn("sudo visudo -f /etc/sudoers.d/omarchy-auto-update", guide)
        self.assertIn("sudo -l", guide)

    def test_download_only_uses_trusted_download_helper_via_sudo_n(self) -> None:
        fake_bin = self.root / "helper-bin"
        fake_bin.mkdir()
        sudo_log = self.root / "helper_sudo.log"
        check_log = self.root / "helper_check.log"

        helper = self.root / "omarchy-auto-update-download"
        helper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        helper.chmod(0o755)

        checkupdates = fake_bin / "checkupdates"
        checkupdates.write_text(
            f"#!/bin/sh\necho \"$*\" >> {check_log}\necho 'linux 6.12 -> 6.13'\nexit 0\n",
            encoding="utf-8",
        )
        checkupdates.chmod(0o755)

        fake_sudo = fake_bin / "sudo"
        fake_sudo.write_text(
            f"#!/bin/sh\necho \"$*\" >> {sudo_log}\nexit 0\n",
            encoding="utf-8",
        )
        fake_sudo.chmod(0o755)

        env = {
            "PATH": str(fake_bin),
            "OMARCHY_AUTO_UPDATE_CHECK_CMD": "",
            "OMARCHY_AUTO_UPDATE_DOWNLOAD_CMD": "",
            "OMARCHY_AUTO_UPDATE_DOWNLOAD_HELPER": str(helper),
        }
        res = self._run_cli("run", "--mode", "download-only", "--force", "--json", env_overrides=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "downloaded")
        sudo_calls = sudo_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(sudo_calls, [f"-n {helper}"])
        # checkupdates ran unprivileged for the check step only, never with --download
        self.assertNotIn("--download", check_log.read_text(encoding="utf-8"))

    def test_download_helper_script_rejects_args_and_non_root(self) -> None:
        helper_script = REPO_ROOT / "scripts" / "omarchy-auto-update-download"
        res_args = subprocess.run(
            ["/bin/sh", str(helper_script), "--extra"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_args.returncode, 2)
        if os.geteuid() != 0:
            res_nonroot = subprocess.run(
                ["/bin/sh", str(helper_script)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_nonroot.returncode, 1)

    def test_download_only_uses_unprivileged_checkupdates_with_private_db(self) -> None:
        fake_bin = self.root / "fake-bin"
        fake_bin.mkdir()
        dl_log = self.root / "dl.log"
        db_log = self.root / "db.log"
        sudo_log = self.root / "sudo.log"
        pacman_log = self.root / "pacman.log"

        checkupdates = fake_bin / "checkupdates"
        checkupdates.write_text(
            f"#!/bin/sh\necho \"$*\" >> {dl_log}\necho \"$CHECKUPDATES_DB\" >> {db_log}\necho 'linux 6.12 -> 6.13'\nexit 0\n",
            encoding="utf-8",
        )
        checkupdates.chmod(0o755)

        fake_sudo = fake_bin / "sudo"
        fake_sudo.write_text(
            f"#!/bin/sh\necho \"$*\" >> {sudo_log}\nexit 99\n",
            encoding="utf-8",
        )
        fake_sudo.chmod(0o755)

        pacman = fake_bin / "pacman"
        pacman.write_text(
            f"#!/bin/sh\necho \"$*\" >> {pacman_log}\nexit 0\n",
            encoding="utf-8",
        )
        pacman.chmod(0o755)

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
        self.assertIn("--download", log_lines)
        self.assertFalse(sudo_log.exists(), "checkupdates must never be elevated via sudo")
        self.assertFalse(pacman_log.exists(), "pacman must never be invoked by download-only")

        expected_db = self.state_home / "omarchy-auto-update" / "checkupdates-db"
        db_lines = db_log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(db_lines)
        self.assertTrue(all(line == str(expected_db) for line in db_lines))
        self.assertEqual(stat.S_IMODE(expected_db.stat().st_mode), 0o700)

    def test_checkupdates_refuses_symlinked_db_dir(self) -> None:
        fake_bin = self.root / "symlink-bin"
        fake_bin.mkdir()
        checkupdates = fake_bin / "checkupdates"
        checkupdates.write_text("#!/bin/sh\necho 'linux 6.12 -> 6.13'\nexit 0\n", encoding="utf-8")
        checkupdates.chmod(0o755)

        state_dir = self.state_home / "omarchy-auto-update"
        state_dir.mkdir(parents=True, exist_ok=True)
        outside = self.root / "outside"
        outside.mkdir()
        (state_dir / "checkupdates-db").symlink_to(outside)

        env = {
            "PATH": str(fake_bin),
            "OMARCHY_AUTO_UPDATE_CHECK_CMD": "",
            "OMARCHY_AUTO_UPDATE_DOWNLOAD_CMD": "",
        }
        res = self._run_cli("run", "--mode", "download-only", "--force", "--json", env_overrides=env)
        self.assertEqual(res.returncode, 1)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "error")
        self.assertIn("symlink", entry["message"].lower())

    def test_download_only_errors_without_checkupdates_never_falls_back_to_pacman(self) -> None:
        fake_bin = self.root / "pacman-only-bin"
        fake_bin.mkdir()
        pacman_log = self.root / "pacman_fallback.log"

        pacman = fake_bin / "pacman"
        pacman.write_text(
            f"#!/bin/sh\necho \"$*\" >> {pacman_log}\necho 'linux 6.12 -> 6.13'\nexit 0\n",
            encoding="utf-8",
        )
        pacman.chmod(0o755)

        env = {
            "PATH": str(fake_bin),
            "OMARCHY_AUTO_UPDATE_CHECK_CMD": "",
            "OMARCHY_AUTO_UPDATE_DOWNLOAD_CMD": "",
        }
        res = self._run_cli("run", "--mode", "download-only", "--force", "--json", env_overrides=env)
        self.assertEqual(res.returncode, 1)
        entry = json.loads(res.stdout)
        self.assertEqual(entry["status"], "error")
        self.assertIn("checkupdates", entry["message"])
        # pacman -Qu may be used for read-only check, but -Syuw must never be invoked
        if pacman_log.exists():
            self.assertNotIn("-Syuw", pacman_log.read_text(encoding="utf-8"))

    def test_timer_refuses_unmanaged_units(self) -> None:
        unit_dir = self.config_home / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        timer_path = unit_dir / "omarchy-auto-update.timer"
        service_path = unit_dir / "omarchy-auto-update.service"
        custom_text = "[Unit]\nDescription=User custom timer\n"
        timer_path.write_text(custom_text, encoding="utf-8")

        for action in ("install", "enable", "disable", "uninstall"):
            res = self._run_cli("timer", action, "--json")
            self.assertEqual(res.returncode, 1, f"expected failure for {action}: {res.stdout}")
            payload = json.loads(res.stdout)
            self.assertIn("unmanaged_units", payload)
            self.assertIn(str(timer_path), payload["unmanaged_units"])
            self.assertEqual(timer_path.read_text(encoding="utf-8"), custom_text)
            self.assertFalse(service_path.exists())

        # Symlinks without ownership must also be rejected even if target has marker
        timer_path.unlink()
        external = self.root / "external.timer"
        external.write_text("# Managed-By: sumoward.auto-update\n[Unit]\n", encoding="utf-8")
        timer_path.symlink_to(external)
        res_sym = self._run_cli("timer", "uninstall", "--json")
        self.assertEqual(res_sym.returncode, 1)
        self.assertTrue(timer_path.is_symlink())

    def test_timer_uninstall_preserves_owned_units_when_disable_fails(self) -> None:
        ok_install = self._run_cli("timer", "install", "--json")
        self.assertEqual(ok_install.returncode, 0, ok_install.stderr)
        install_payload = json.loads(ok_install.stdout)
        service_path = Path(install_payload["service_path"])
        timer_path = Path(install_payload["timer_path"])

        fake_bin = self.root / "fail-disable-bin"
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
        # Owned unit files must be preserved when disable fails
        self.assertTrue(service_path.is_file())
        self.assertTrue(timer_path.is_file())

    def test_timer_uninstall_preserves_owned_units_when_daemon_reload_fails(self) -> None:
        ok_install = self._run_cli("timer", "install", "--json")
        self.assertEqual(ok_install.returncode, 0, ok_install.stderr)
        install_payload = json.loads(ok_install.stdout)
        service_path = Path(install_payload["service_path"])
        timer_path = Path(install_payload["timer_path"])

        fake_bin = self.root / "fail-reload-bin"
        fake_bin.mkdir()
        call_log = self.root / "systemctl_calls.log"
        fake_systemctl = fake_bin / "systemctl"
        fake_systemctl.write_text(
            f"#!/bin/sh\n"
            f"echo \"$*\" >> {call_log}\n"
            f"case \"$*\" in\n"
            f"  *daemon-reload*) echo 'daemon-reload bus error' >&2; exit 1 ;;\n"
            f"  *) exit 0 ;;\n"
            f"esac\n",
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
        self.assertTrue(payload["disabled"])
        self.assertFalse(payload["daemon_reloaded"])
        self.assertTrue(any("daemon-reload failed" in e for e in payload["errors"]))
        # Owned unit files must be preserved when daemon-reload fails
        self.assertTrue(service_path.is_file())
        self.assertTrue(timer_path.is_file())

    def test_timer_uninstall_disables_before_unlink_and_reloads_on_success(self) -> None:
        ok_install = self._run_cli("timer", "install", "--json")
        self.assertEqual(ok_install.returncode, 0, ok_install.stderr)
        install_payload = json.loads(ok_install.stdout)
        service_path = Path(install_payload["service_path"])
        timer_path = Path(install_payload["timer_path"])

        fake_bin = self.root / "ok-systemctl-bin"
        fake_bin.mkdir()
        call_log = self.root / "systemctl_ok.log"
        fake_systemctl = fake_bin / "systemctl"
        fake_systemctl.write_text(
            f"#!/bin/sh\n"
            f"if [ -f '{timer_path}' ]; then state=present; else state=absent; fi\n"
            f"echo \"$* [timer=$state]\" >> {call_log}\n"
            f"exit 0\n",
            encoding="utf-8",
        )
        fake_systemctl.chmod(0o755)

        res = self._run_cli(
            "timer",
            "uninstall",
            "--json",
            env_overrides={
                "OMARCHY_AUTO_UPDATE_NO_SYSTEMCTL": "0",
                "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
            },
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertTrue(payload["uninstalled"])
        self.assertFalse(service_path.exists())
        self.assertFalse(timer_path.exists())
        calls = call_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn("disable --now omarchy-auto-update.timer [timer=present]", calls[0])
        self.assertIn("daemon-reload [timer=absent]", calls[1])


if __name__ == "__main__":
    unittest.main()
