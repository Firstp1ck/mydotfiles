#!/usr/bin/env python3
"""Isolated regression tests for LM Studio discovery during Waybar startup."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from xml.etree import ElementTree

WAYBAR_DIR = Path(__file__).resolve().parents[1]


class LMStudioStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="waybar-lmstudio-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.scripts = self.home / ".config/waybar/scripts"
        self.scripts.mkdir(parents=True)
        for name in (
            "lmstudio_cli.sh",
            "lmstudio_generate_menu.sh",
            "lmstudio_update_config.sh",
            "lmstudio_status.sh",
            "lmstudio_change_model.sh",
            "lmstudio_eject_model.sh",
            "waybar_launch.sh",
        ):
            source = WAYBAR_DIR / "scripts" / name
            if source.exists():
                shutil.copy2(source, self.scripts / name)
        self.template = self.scripts.parent / "config.jsonc"
        shutil.copy2(WAYBAR_DIR / "config.jsonc", self.template)
        # LM Studio is an optional module; enable it the way a user would.
        self.local_config = self.scripts.parent / "config.local.jsonc"
        shutil.copy2(WAYBAR_DIR / "optional-modules.jsonc.example", self.local_config)
        self.cache = self.home / ".cache/waybar"
        self.cache.mkdir(parents=True)
        self.tools = self.root / "tools"
        self.tools.mkdir()
        for name in (
            "bash", "python3", "mkdir", "dirname", "mktemp", "rm", "mv",
            "awk", "timeout", "cat", "head", "sleep", "jq", "tee",
        ):
            executable = shutil.which(name)
            self.assertIsNotNone(executable, name)
            (self.tools / name).symlink_to(executable)
        self.log = self.root / "cli.log"
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
            "PATH": str(self.tools),
            "CLI_LOG": str(self.log),
            "CHILD_PID": str(self.root / "child.pid"),
            "WAYBAR_ARGS": str(self.root / "waybar.args"),
            "WAYBAR_BIN": str(self.tools / "waybar"),
        }
        for name in (
            "LMSTUDIO_MENU_FILE", "LMSTUDIO_MENU_ACTIONS_FILE",
            "WAYBAR_TEMPLATE_CONFIG", "WAYBAR_GENERATED_CONFIG", "WAYBAR_LOCAL_CONFIG",
        ):
            self.env.pop(name, None)
        self.executable(self.tools / "curl", "exit 0")
        self.executable(self.tools / "gdbus", "exit 0")
        self.executable(self.tools / "notify-send", "exit 0")
        self.executable(
            self.tools / "waybar",
            'printf "%s\\n" "$@" > "$WAYBAR_ARGS"',
        )
        self.executable(self.scripts / "temperature_resolve_path.sh", "exit 0")

    @staticmethod
    def executable(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    def cli(self, body=None, path=None):
        if body is None:
            body = 'printf "LLM PARAMS SIZE\\nexample/model 7B 4GB\\n\\n"'
        return self.executable(
            path or self.tools / "lms",
            'printf "%s %s\\n" "$0" "$*" >> "$CLI_LOG"\n' + body,
        )

    def bundled_cli(self, body=None):
        daemon = self.home / ".lmstudio/llmster/version with spaces/llmster"
        self.executable(daemon, "exit 0")
        metadata = self.home / ".lmstudio/.internal/llmster-install-location.json"
        metadata.parent.mkdir(parents=True, exist_ok=True)
        metadata.write_text(json.dumps({"path": str(daemon)}), encoding="utf-8")
        return self.cli(body, daemon.parent / ".bundle/lms")

    def run_command(self, args, timeout=10):
        started = time.monotonic()
        with subprocess.Popen(
            args,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as process:
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                self.fail(f"Command exceeded {timeout}s: {args}")
        result = subprocess.CompletedProcess(args, process.returncode, stdout, stderr)
        return result, time.monotonic() - started

    def run_script(self, name, *args):
        return self.run_command(["/bin/bash", str(self.scripts / name), *args])[0]

    def resolve_cli(self):
        result, _ = self.run_command([
            "/bin/bash", "-c", 'source "$1"; lmstudio_resolve_cli',
            "bash", str(self.scripts / "lmstudio_cli.sh"),
        ])
        return result

    def assert_menu(self, expected):
        menu = ElementTree.parse(self.cache / "lmstudio_menu.xml")
        ids = [
            item.get("id")
            for item in menu.findall(".//object[@class='GtkMenuItem']")
        ]
        actions_text = (self.cache / "lmstudio_menu_actions.jsonc").read_text()
        actions = json.loads(re.sub(r"^\s*//.*$", "", actions_text, flags=re.MULTILINE))
        if expected:
            self.assertEqual(ids, [name.replace("/", "-") for name in expected])
            self.assertEqual(set(ids), set(actions))
        else:
            self.assertEqual(ids, ["no-models"])
            self.assertEqual(actions, {})
            self.assertEqual(
                menu.find(".//property[@name='sensitive']").text, "False"
            )
        return actions

    def test_resolver_prefers_daemon_bundle_over_path_and_user_cli(self):
        self.cli("exit 23")
        self.cli("exit 24", self.home / ".lmstudio/bin/lms")
        bundled = self.bundled_cli()
        result = self.resolve_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(bundled))

    def test_resolver_falls_back_to_path_without_daemon(self):
        cli = self.cli()
        result = self.resolve_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(cli))

    def test_resolver_falls_back_to_user_cli(self):
        cli = self.cli(path=self.home / ".lmstudio/bin/lms")
        result = self.resolve_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(cli))

    def test_resolver_ignores_invalid_metadata_and_missing_bundle(self):
        cli = self.cli()
        metadata = self.home / ".lmstudio/.internal/llmster-install-location.json"
        metadata.parent.mkdir(parents=True)
        for value in ("{broken", "[]", '{"path": null}', '{"path": "relative/llmster"}'):
            with self.subTest(value=value):
                metadata.write_text(value)
                result = self.resolve_cli()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), str(cli))
        bundled = self.bundled_cli()
        bundled.unlink()
        self.assertEqual(self.resolve_cli().stdout.strip(), str(cli))

    def test_resolver_reports_no_cli(self):
        self.assertNotEqual(self.resolve_cli().returncode, 0)

    def test_generator_prefers_compatible_bundle(self):
        self.cli("exit 23")
        bundled = self.bundled_cli()
        result = self.run_script("lmstudio_generate_menu.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu(["example/model"])
        self.assertIn(str(bundled), self.log.read_text())

    def test_cli_failure_keeps_waybar_startable(self):
        self.cli('echo "unsupported daemon" >&2; exit 7')
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Warning:", result.stderr)
        self.assertIn("unsupported daemon", result.stderr)
        self.assert_menu([])
        generated = self.cache / "config.generated.jsonc"
        json.loads(generated.read_text())
        self.assertEqual(
            Path(self.env["WAYBAR_ARGS"]).read_text().splitlines(),
            ["-c", str(generated)],
        )

    def test_base_config_starts_waybar_without_lmstudio(self):
        self.local_config.unlink()
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        generated = self.cache / "config.generated.jsonc"
        self.assertEqual(
            json.loads(generated.read_text()),
            json.loads(self.template.read_text()),
        )
        self.assertFalse((self.cache / "lmstudio_menu.xml").exists())
        self.assertFalse(self.log.exists())
        self.assertEqual(
            Path(self.env["WAYBAR_ARGS"]).read_text().splitlines(),
            ["-c", str(generated)],
        )

    def test_local_style_is_passed_when_present(self):
        style = self.scripts.parent / "style.local.css"
        style.write_text('@import "style.css";\n')
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            Path(self.env["WAYBAR_ARGS"]).read_text().splitlines()[-2:],
            ["-s", str(style)],
        )

    def test_invalid_local_config_is_a_hard_error(self):
        # A block comment must still separate tokens, and an unclosed one must
        # not swallow the rest of the file.
        for text in ('{"broken":\n', '{"height": 2/* token boundary */4}\n', '{} /* opened but never closed\n'):
            with self.subTest(text=text):
                self.local_config.write_text(text)
                result = self.run_script("waybar_launch.sh")
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(Path(self.env["WAYBAR_ARGS"]).exists())

    def test_comment_like_text_in_local_strings_is_kept(self):
        self.local_config.write_text(
            '{\n  // line comment\n  "format": "a // b /* c */ d", /* block */ "height": 24\n}\n'
        )
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        generated = json.loads((self.cache / "config.generated.jsonc").read_text())
        self.assertEqual(generated["format"], "a // b /* c */ d")
        self.assertEqual(generated["height"], 24)

    def test_waybar_failure_is_logged_and_preserved_after_success(self):
        self.cli()
        self.executable(
            self.tools / "waybar",
            'echo "Waybar test output"; echo "Waybar startup failure" >&2; exit 42',
        )
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 42)
        logs = list((self.home / ".local/state/waybar").glob("launch-*.log"))
        self.assertEqual(len(logs), 1)
        failed_log = logs[0]
        evidence = failed_log.read_text()
        self.assertIn("Waybar test output", evidence)
        self.assertIn("Waybar startup failure", evidence)
        self.assertIn("exited with status 42", evidence)
        self.assertEqual(failed_log.stat().st_mode & 0o777, 0o600)

        self.executable(self.tools / "waybar", "exit 0")
        self.assertEqual(self.run_script("waybar_launch.sh").returncode, 0)
        self.assertEqual(failed_log.read_text(), evidence)
        self.assertEqual(len(list(failed_log.parent.glob("launch-*.log"))), 2)

    def test_config_generation_failure_is_logged(self):
        self.template.write_text('{"broken":\n')
        result = self.run_script("waybar_launch.sh")
        self.assertNotEqual(result.returncode, 0)
        logs = list((self.home / ".local/state/waybar").glob("launch-*.log"))
        self.assertEqual(len(logs), 1)
        evidence = logs[0].read_text()
        self.assertIn("Generating configuration", evidence)
        self.assertIn("Error:", evidence)
        self.assertIn("exited with status 1", evidence)
        self.assertFalse(Path(self.env["WAYBAR_ARGS"]).exists())

    def test_failure_reuses_sanitized_model_cache(self):
        self.cli()
        self.assertEqual(self.run_script("lmstudio_generate_menu.sh").returncode, 0)
        self.cli('echo "backend unavailable" >&2; exit 3')
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu(["example/model"])
        self.assertIn("cached", result.stderr.lower())
        self.assertFalse(list(self.cache.glob("lms-ls.*")))
        self.assertFalse(list(self.cache.glob("lmstudio_models.tmp.*")))

    def test_missing_cli_reuses_cache(self):
        (self.cache / "lmstudio_models").write_text("example/cached\n")
        result = self.run_script("lmstudio_generate_menu.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu(["example/cached"])
        self.assertIn("Warning:", result.stderr)

    def test_no_cli_and_no_cache_generates_empty_menu(self):
        result = self.run_script("waybar_launch.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu([])

    def test_unsafe_cached_models_are_not_rendered_as_actions(self):
        (self.cache / "lmstudio_models").write_text(
            "example/cached\n$(touch bad)\n<a>\n../unsafe\n"
        )
        result = self.run_script("lmstudio_generate_menu.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        actions = self.assert_menu(["example/cached"])
        self.assertNotIn("touch bad", str(actions))
        self.assertIn("Warning:", result.stderr)

    def test_cached_menu_ids_remain_unique(self):
        (self.cache / "lmstudio_models").write_text(
            "example/foo-bar\nexample-foo/bar\nexample/foo-bar\n"
        )
        result = self.run_script("lmstudio_update_config.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu(["example/foo-bar"])
        json.loads((self.cache / "config.generated.jsonc").read_text())

    def test_successful_empty_list_replaces_stale_cache(self):
        (self.cache / "lmstudio_models").write_text("example/stale\n")
        self.cli('printf "No models available\\n"')
        result = self.run_script("lmstudio_generate_menu.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu([])
        self.assertEqual((self.cache / "lmstudio_models").read_text().strip(), "")

    def test_only_safe_llm_models_are_cached_and_limited(self):
        models = [f"example/model-{index}" for index in range(25)]
        output = (
            "LLM PARAMS SIZE\n"
            + "\n".join(f"{name} 7B 4GB" for name in models)
            + "\n<unsafe> 7B 4GB\n\nEMBEDDING PARAMS SIZE\nembed/model 1B 1GB\n"
        )
        self.cli("cat <<'MODELS'\n" + output + "\nMODELS")
        result = self.run_script("lmstudio_generate_menu.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_menu(models[:20])
        self.assertEqual(
            (self.cache / "lmstudio_models").read_text().splitlines(), models[:20]
        )

    def test_invalid_template_remains_a_hard_error(self):
        self.cli()
        generated = self.cache / "config.generated.jsonc"
        generated.write_text('{"previous": true}\n')
        self.template.write_text('{"broken":\n')
        result = self.run_script("waybar_launch.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(Path(self.env["WAYBAR_ARGS"]).exists())
        self.assertEqual(json.loads(generated.read_text()), {"previous": True})

    def test_discovery_timeout_still_launches_waybar(self):
        self.cli("sleep 60")
        result, elapsed = self.run_command([
            "/bin/bash", str(self.scripts / "waybar_launch.sh")
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 8)
        self.assertIn("timed out", result.stderr.lower())
        self.assert_menu([])

    def test_timeout_kills_term_resistant_child(self):
        self.cli(
            'trap "" TERM\n'
            '(trap "" TERM; exec sleep 60) &\n'
            'echo "$!" > "$CHILD_PID"\nwait'
        )
        result, elapsed = self.run_command([
            "/bin/bash", str(self.scripts / "lmstudio_generate_menu.sh")
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 8)
        pid = int(Path(self.env["CHILD_PID"]).read_text())
        stat = Path(f"/proc/{pid}/stat")
        self.assertTrue(not stat.exists() or stat.read_text().split()[2] == "Z")
        self.assertIn("timed out", result.stderr.lower())

    def test_status_uses_bundle_and_bounds_hanging_query(self):
        self.cli("exit 23")
        self.bundled_cli('printf "IDENTIFIER\\nexample/model\\n"')
        result = self.run_script("lmstudio_status.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("example/model", json.loads(result.stdout)["tooltip"])
        self.bundled_cli("sleep 60")
        result, elapsed = self.run_command([
            "/bin/bash", str(self.scripts / "lmstudio_status.sh")
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 5)
        self.assertIn("unavailable", json.loads(result.stdout)["tooltip"].lower())

    def test_model_actions_share_compatible_cli_selection(self):
        self.cli("exit 23")
        bundled = self.bundled_cli(
            'if [[ "$1" == ps ]]; then printf "IDENTIFIER\\nexample/model\\n"; fi'
        )
        for script, args in (
            ("lmstudio_eject_model.sh", []),
            ("lmstudio_change_model.sh", ["example/model"]),
        ):
            with self.subTest(script=script):
                result = self.run_script(script, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.log.read_text()
        self.assertIn(str(bundled), calls)
        self.assertNotIn(str(self.tools / "lms"), calls)


if __name__ == "__main__":
    unittest.main()
