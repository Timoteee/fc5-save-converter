import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fc5_engine import plan, execute


def ubisoft(slot):
    header = bytearray(552)
    header[:4] = b"\x24\x02\0\0"
    name = (f"saveSlot{slot}.sav.12345" + "\0").encode("utf-16-le")
    header[40:40 + len(name)] = name
    return bytes(header) + b"\x5a" * 32


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "1.save"
        self.source.write_bytes(ubisoft(1))

    def test_roundtrip_containers_not_game_compatibility(self):
        forward = plan("u2c", self.source, profile_id="12345")
        self.assertFalse(forward.output.exists())
        self.assertEqual(execute(forward)[0].status, "Written")
        cdx = forward.jobs[0].target
        self.assertEqual(cdx.read_bytes()[272:], self.source.read_bytes()[552:])
        reverse = plan("c2u", cdx, self.root / "reverse", self.source)
        self.assertEqual(execute(reverse)[0].status, "Written")
        self.assertEqual(reverse.jobs[0].target.read_bytes(), self.source.read_bytes())

    def test_unknown_and_truncated_saves_skipped(self):
        for data in (b"bad", b"INVALID" + b"\x1f" * 1000):
            self.source.write_bytes(data)
            review = plan("u2c", self.source, profile_id="12345")
            self.assertFalse(review.jobs)
            self.assertEqual(len(review.problems), 1)
            self.assertFalse(review.output.exists())

    def test_existing_destination_and_race_never_overwrite(self):
        review = plan("u2c", self.source, profile_id="12345")
        review.output.mkdir()
        target = review.jobs[0].target
        target.write_bytes(b"existing")
        self.assertEqual(execute(review)[0].status, "Failed")
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertFalse(plan("u2c", self.source, profile_id="12345").jobs)
        self.assertEqual(list(review.output.iterdir()), [target])

    def test_publish_failure_cleans_stage_and_preserves_original(self):
        review = plan("u2c", self.source, profile_id="12345")
        with patch("fc5_engine.os.link", side_effect=OSError("simulated failure")):
            self.assertEqual(execute(review)[0].status, "Failed")
        self.assertFalse(list(review.output.iterdir()))
        self.assertEqual(self.source.read_bytes(), ubisoft(1))

    def test_mismatched_cdx_size_and_slot(self):
        review = plan("u2c", self.source, profile_id="12345")
        cdx = self.root / "0x2.sav"
        cdx.write_bytes(review.jobs[0].data)
        self.assertIn("Header identifies slot", plan("c2u", cdx, reference=self.source).problems[0])
        cdx = self.root / "0x1.sav"
        cdx.write_bytes(review.jobs[0].data[:-1])
        self.assertIn("payload length", plan("c2u", cdx, reference=self.source).problems[0])

    def test_cli_dry_run_and_partial_failure_exit_code(self):
        (self.root / "2.save").write_bytes(b"bad")
        cli = Path(__file__).resolve().parents[1] / "uplay_to_codx_converter.py"
        command = [sys.executable, str(cli), "-r", str(self.root), "--profile-id", "12345"]
        result = subprocess.run(command + ["--dry-run"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse((self.root / "FC5 Converted").exists())
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertTrue((self.root / "FC5 Converted" / "0x1.sav").exists())


if __name__ == "__main__":
    unittest.main()
