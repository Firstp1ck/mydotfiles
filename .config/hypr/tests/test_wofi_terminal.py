"""Run with python3 -B -m unittest discover -s .config/hypr/tests -v."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
PROBE = """
import os
import sys
sys.path.insert(0, os.environ['LAUNCHER_SCRIPTS'])
from wofi_live import Gio, launch_application
app = Gio.DesktopAppInfo.new_from_filename(os.environ['DESKTOP_FILE'])
assert launch_application(app, None)
"""
FAKE_EXECUTABLE = """#!/usr/bin/python3
import json
import os
from pathlib import Path
import sys
Path(os.environ['LAUNCH_CAPTURE']).write_text(json.dumps({
    'program': Path(sys.argv[0]).name,
    'args': sys.argv[1:],
    'cwd': os.getcwd(),
}))
"""


class TerminalLaunchTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="wofi-terminal-test % ")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.capture = self.root / "capture.json"
        self.desktop = self.root / "probe.desktop"
        for name in ("kitty", "konsole", "other terminal", "probe-app", "btop"):
            executable = self.root / name
            executable.write_text(FAKE_EXECUTABLE)
            executable.chmod(0o755)
        self.env = {**os.environ, "PATH": str(self.root),
                    "LAUNCHER_SCRIPTS": str(SCRIPTS),
                    "LAUNCH_CAPTURE": str(self.capture),
                    "DESKTOP_FILE": str(self.desktop)}
        self.env.pop("TERMINAL", None)

    def entry(self, *, command="probe-app", terminal=True, extra=""):
        self.desktop.write_text(
            "[Desktop Entry]\nType=Application\nName=Probe App\n"
            "Icon=utilities-terminal\n"
            f"Exec={command}\nTerminal={'true' if terminal else 'false'}\n{extra}"
        )

    def launch(self):
        result = subprocess.run([sys.executable, "-B", "-c", PROBE],
                                env=self.env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                return json.loads(self.capture.read_text())
            except (FileNotFoundError, json.JSONDecodeError):
                time.sleep(0.01)
        self.fail("Gio did not invoke the fake executable")

    def test_terminal_app_defaults_to_kitty_even_with_konsole_installed(self):
        self.entry(command='probe-app --label "two words"')
        launch = self.launch()
        self.assertEqual(launch["program"], "kitty")
        self.assertEqual(launch["args"], ["-e", "probe-app", "--label", "two words"])

    def test_terminal_environment_supports_quoted_executable_and_arguments(self):
        self.env["TERMINAL"] = '"other terminal" --title "10% done"'
        self.entry()
        launch = self.launch()
        self.assertEqual(launch["program"], "other terminal")
        self.assertEqual(launch["args"], ["--title", "10% done", "-e", "probe-app"])

    def test_nonterminal_app_launch_is_unchanged(self):
        self.env["TERMINAL"] = "missing-terminal"
        self.entry(command='probe-app --label "two words"', terminal=False)
        launch = self.launch()
        self.assertEqual(launch["program"], "probe-app")
        self.assertEqual(launch["args"], ["--label", "two words"])

    def test_desktop_working_directory_is_preserved(self):
        working_directory = self.root / "working directory"
        working_directory.mkdir()
        self.entry(extra=f"Path={working_directory}\n")
        self.assertEqual(self.launch()["cwd"], str(working_directory))

    def test_desktop_field_codes_are_expanded_without_shell_execution(self):
        self.entry(command='probe-app %c %k %i %% %%k %f %F %u %U "$(touch sentinel)"')
        launch = self.launch()
        self.assertEqual(launch["args"], ["-e", "probe-app", "Probe App", str(self.desktop),
                                          "--icon", "utilities-terminal", "%", "%k",
                                          "$(touch sentinel)"])
        self.assertFalse((self.root / "sentinel").exists())

    def test_terminal_entry_does_not_bypass_wrapper_via_dbus(self):
        self.entry(extra="DBusActivatable=true\n")
        self.assertEqual(self.launch()["program"], "kitty")

    def test_blank_terminal_preference_reports_error(self):
        self.env["TERMINAL"] = "   "
        self.entry()
        result = subprocess.run([sys.executable, "-B", "-c", PROBE],
                                env=self.env, capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("TERMINAL must name a terminal executable", result.stderr)
        self.assertFalse(self.capture.exists())

    @unittest.skipUnless(Path("/usr/share/applications/btop.desktop").exists(), "btop is not installed")
    def test_installed_btop_entry_uses_kitty(self):
        self.env["DESKTOP_FILE"] = "/usr/share/applications/btop.desktop"
        self.env["TERMINAL"] = "kitty"
        launch = self.launch()
        self.assertEqual(launch["program"], "kitty")
        self.assertEqual(launch["args"], ["-e", "btop"])


if __name__ == "__main__":
    unittest.main()
