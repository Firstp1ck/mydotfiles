#!/usr/bin/env python3
"""Exercise update tooltip output and wrapper process cleanup with a fake producer."""

from __future__ import annotations

import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import unittest
from xml.etree import ElementTree


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/updates_status.sh"


class UpdatesStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        producer = self.root / "waybar-module-pacman-updates"
        producer.write_text(
            "#!/usr/bin/env python3\n"
            "import os, pathlib, signal, sys\n"
            "root = pathlib.Path(os.environ['TEST_UPDATES_ROOT'])\n"
            "(root / 'pid').write_text(str(os.getpid()))\n"
            "(root / 'args').write_text(' '.join(sys.argv[1:]))\n"
            "print((root / 'input').read_text(), end='', flush=True)\n"
            "if os.environ.get('TEST_UPDATES_WAIT') == '1':\n"
            "    signal.pause()\n"
            "sys.exit(int(os.environ.get('TEST_UPDATES_EXIT', '0')))\n"
        )
        producer.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.root}:{os.environ['PATH']}",
            "TEST_UPDATES_ROOT": str(self.root),
        }

    def run_status(self, *payloads: dict, exit_status: int = 0) -> list[dict]:
        (self.root / "input").write_text(
            "".join(json.dumps(payload) + "\n" for payload in payloads)
        )
        result = subprocess.run(
            [str(SCRIPT)], env={**self.env, "TEST_UPDATES_EXIT": str(exit_status)},
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, exit_status, result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    @staticmethod
    def table(rows: list[str]) -> str:
        return "<span font-family='monospace'>" + "\n".join(rows) + "</span>"

    def test_large_list_is_bounded_and_preserves_status(self) -> None:
        rows = [f"package-{i:04}  1.0-1  -> 2.0-1  " for i in range(1000)]
        payload = {"text": "1000", "alt": "has-updates", "class": ["pending"],
                   "percentage": 42, "tooltip": self.table(rows)}
        output = self.run_status(payload)[0]
        self.assertEqual({k: v for k, v in output.items() if k != "tooltip"},
                         {k: v for k, v in payload.items() if k != "tooltip"})
        markup = ElementTree.fromstring("<root>" + output["tooltip"] + "</root>")
        table = markup.find("span")
        self.assertIsNotNone(table)
        self.assertEqual(table.attrib["allow_breaks"], "false")
        self.assertEqual(table.text.splitlines(), [row.rstrip() for row in rows[:20]])
        text = "".join(markup.itertext())
        self.assertIn("1000 updates available", text)
        self.assertIn("980 more updates.", text)
        self.assertIn('To see all updates, open the right-click menu\nand choose "Check for updates".', text)
        self.assertLessEqual(len(text.splitlines()), 30)

    def test_short_table_retains_markup_and_versions(self) -> None:
        rows = ["libfoo  1:2.0-1 -> 1:2.0-2", "foo&amp;bar  1.0 -> 2.0"]
        output = self.run_status({"tooltip": self.table(rows)})[0]
        root = ElementTree.fromstring("<root>" + output["tooltip"] + "</root>")
        self.assertIn("foo&bar  1.0 -> 2.0", "".join(root.itertext()))
        self.assertNotIn("more updates", output["tooltip"])
        self.assertIn("--max-version-length 16", (self.root / "args").read_text())

    def test_exact_preview_limit_does_not_claim_omitted_updates(self) -> None:
        output = self.run_status({"tooltip": self.table(["pkg 1 -> 2"] * 20)})[0]
        self.assertNotIn("more updates", output["tooltip"])

    def test_empty_plain_and_successive_messages(self) -> None:
        payloads = [{}, {"tooltip": None}, {"tooltip": ""},
                    {"tooltip": "System updated", "alt": "updated"}]
        outputs = self.run_status(*payloads)
        for output in outputs:
            self.assertIn("Left click: start system update", output["tooltip"])
            self.assertIn("Right click: update options", output["tooltip"])
        self.assertTrue(outputs[-1]["tooltip"].endswith("\n\nSystem updated"))

    def test_producer_failure_status_is_preserved(self) -> None:
        self.run_status({"tooltip": "Query failed"}, exit_status=7)

    def test_sigterm_reaps_producer_and_formatter(self) -> None:
        (self.root / "input").write_text(json.dumps({"tooltip": "System updated"}) + "\n")
        process = subprocess.Popen(
            [str(SCRIPT)], env={**self.env, "TEST_UPDATES_WAIT": "1"},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            self.assertTrue(select.select([process.stdout], [], [], 5)[0],
                            "No streaming JSON received")
            self.assertIn("System updated", json.loads(process.stdout.readline())["tooltip"])
            children = Path(f"/proc/{process.pid}/task/{process.pid}/children").read_text().split()
            self.assertIn((self.root / "pid").read_text(), children)
            self.assertEqual(len(children), 2)
            process.terminate()
            process.communicate(timeout=5)
            self.assertEqual(process.returncode, 143)
            for child in children:
                self.assertFalse(Path(f"/proc/{child}").exists(), f"Child {child} survived")
        finally:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()
