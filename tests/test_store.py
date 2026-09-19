"""DumpStore tests (no network, temp dirs)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sfdocs.store import DumpStore


class TestDumpStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "out"
        self.store = DumpStore(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_and_resume(self):
        calls = []

        def job():
            calls.append(1)
            self.store.write("a/b.md", "# Hello\n")
            return "ok"

        self.store.write("a/b.md", "# Hello\n")   # file exists, manifest empty
        self.assertTrue(self.store.is_done("a/b.md"))   # file-existence resume
        stats = self.store.run_jobs([("a/b.md", job)], label="t", retry_passes=1)
        self.assertEqual(stats.get("ok", 0), 0)    # skipped: already on disk
        self.assertEqual(calls, [])

    def test_retry_pass_recovers(self):
        flaky = {"n": 0}

        def bad_job():
            flaky["n"] += 1
            if flaky["n"] < 2:
                return "fail_http_403"
            self.store.write("x.md", "content")
            return "ok"

        stats = self.store.run_jobs([("x.md", bad_job)], label="t",
                                    retry_passes=3, cooldown=0)
        self.assertEqual(stats.get("ok"), 1)
        self.assertTrue((self.root / "x.md").exists())
        self.assertEqual(self.store.manifest["x.md"], "ok")

    def test_manifest_roundtrip(self):
        self.store.mark("p.md", "no_md")
        self.store.flush()
        again = DumpStore(self.root)
        self.assertEqual(again.manifest["p.md"], "no_md")

    def test_summary(self):
        self.store.mark("a.md", "ok")
        self.store.mark("b.md", "no_md")
        s = self.store.summary()
        self.assertEqual(s.get("ok"), 1)
        self.assertEqual(s.get("no"), 1)


if __name__ == "__main__":
    unittest.main()
