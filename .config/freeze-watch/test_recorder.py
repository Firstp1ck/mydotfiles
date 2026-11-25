import copy
import gzip
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


loader = importlib.machinery.SourceFileLoader("freeze_recorder", str(Path(__file__).with_name("freeze-watch")))
spec = importlib.util.spec_from_loader(loader.name, loader)
recorder = importlib.util.module_from_spec(spec)
loader.exec_module(recorder)


def sample(now, total=0, oom=0):
    return {"mono": now, "memory_kib": {"MemAvailable": 16 * 1024**2},
            "psi": {name: {"full": {"total": total}} for name in ("io", "memory")},
            "groups": {"build": {"memory.events": f"oom_kill {oom}"}}, "probes": {}}


class RecorderTests(unittest.TestCase):
    def test_proc_stat_handles_parentheses_in_name(self):
        fields = ["S"] + ["0"] * 21
        fields[1], fields[9], fields[11], fields[12], fields[19], fields[21] = "9", "3", "20", "30", "100", "4"
        value = recorder.parse_stat("42 (worker ) name) " + " ".join(fields))
        self.assertEqual(value["name"], "worker ) name")
        self.assertEqual((value["start_ticks"], value["cpu_ticks"], value["major_faults"]), (100, 50, 3))
        self.assertEqual(value["rss_bytes"], 4 * recorder.PAGE_SIZE)

    def test_pid_reuse_does_not_produce_false_io(self):
        old = {"start_ticks": 1, "cpu_ticks": 10, "read_bytes": 99, "write_bytes": 99}
        new = {"start_ticks": 2, "cpu_ticks": 2000, "read_bytes": 10000, "write_bytes": 10000}
        self.assertIsNone(recorder.process_rates(new, old, 5)["read_Bps"])

    def test_counter_reset_and_rate(self):
        self.assertEqual(recorder.delta(2, 99), 0)
        old = {"start_ticks": 1, "cpu_ticks": 0, "read_bytes": 0, "write_bytes": 0}
        new = dict(old, cpu_ticks=recorder.HZ * 2, read_bytes=100, write_bytes=20)
        self.assertEqual(recorder.process_rates(new, old, 2), {"cpu_percent": 100.0, "read_Bps": 50, "write_Bps": 10})

    def test_psi_parser_preserves_totals(self):
        value = recorder.psi("some avg10=1.20 avg60=0.50 total=123456\nfull avg10=0.10 total=100")
        self.assertEqual(value["some"]["total"], 123456)
        self.assertEqual(value["full"]["avg10"], 0.1)

    def test_historical_oom_is_not_a_new_incident(self):
        triggers = recorder.Triggers()
        self.assertEqual(triggers.evaluate(sample(1, oom=2)), [])
        self.assertEqual(triggers.evaluate(sample(2, oom=2)), [])
        self.assertIn("new-oom-kill:build", triggers.evaluate(sample(3, oom=3)))

    def test_pressure_requires_three_samples(self):
        triggers = recorder.Triggers()
        triggers.evaluate(sample(0))
        self.assertEqual(triggers.evaluate(sample(1, 400000)), [])
        self.assertEqual(triggers.evaluate(sample(2, 800000)), [])
        self.assertIn("resource-pressure", triggers.evaluate(sample(3, 1200000)))

    def test_timeout_and_cooldown(self):
        triggers = recorder.Triggers()
        triggers.evaluate(sample(0))
        value = sample(1)
        value["probes"] = {"hyprland": {"timeout": True}}
        self.assertIn("hyprland-ipc-timeout", triggers.evaluate(value))
        value = copy.deepcopy(value)
        value["mono"] = 2
        self.assertEqual(triggers.evaluate(value), [])

    def test_stalled_probe_is_distinguished_from_timeout(self):
        triggers = recorder.Triggers()
        triggers.evaluate(sample(10))
        value = sample(11)
        value["probes"] = {"stage": "gpu", "cycle_started": 0}
        self.assertIn("probe-worker-stalled:gpu", triggers.evaluate(value))

    def test_capture_coalesces_markers_and_is_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            instance = recorder.Recorder(root / "state", root / "run")
            instance.ring.append(sample(1))
            with patch.object(recorder, "context_snapshot", return_value={"test": True}):
                instance.capture(["test-trigger"], 1)
                instance.context_thread.join(timeout=1)
                instance.capture(["manual-marker"], 2)
                instance.finish_capture()
            with gzip.open(instance.last_capture, "rt") as stream:
                capture = json.load(stream)
            self.assertEqual(set(capture["reasons"]), {"test-trigger", "manual-marker"})
            self.assertEqual(capture["context"], {"test": True})
            self.assertEqual(len(capture["samples"]), 1)
            instance.handler.close()

    def test_retention_preserves_newest_ten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for number in range(14):
                (root / f"incident-{number:03}.json.gz").write_bytes(b"test")
            recorder.prune(root)
            self.assertEqual(len(list(root.iterdir())), 10)
            self.assertTrue((root / "incident-013.json.gz").exists())
            self.assertFalse((root / "incident-000.json.gz").exists())

    def test_retention_enforces_total_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "samples.jsonl").write_bytes(b"x" * 20)
            (root / "incident-001.json.gz").write_bytes(b"y" * 20)
            with patch.object(recorder, "TOTAL_LIMIT", 30):
                recorder.prune(root)
            self.assertFalse((root / "incident-001.json.gz").exists())
            self.assertTrue((root / "samples.jsonl").exists())

    def test_context_command_output_is_bounded(self):
        result = recorder.command_text(["python3", "-c", "print('x'*100000)"], limit=1024)
        self.assertEqual(len(result["text"]), 1024)
        self.assertTrue(result["truncated"])

    def test_context_command_deadline_stops_its_own_child(self):
        result = recorder.command_text(["python3", "-c", "import time; time.sleep(20)"])
        self.assertTrue(result["deadline_reached"])
        self.assertLess(result["returncode"], 0)

    def test_previous_incident_is_discoverable_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state"
            state.mkdir()
            capture = state / "incident-001.json.gz"
            capture.write_bytes(b"saved")
            instance = recorder.Recorder(state, root / "run")
            self.assertEqual(instance.last_capture, str(capture))
            instance.handler.close()


if __name__ == "__main__":
    unittest.main()
