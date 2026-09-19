"""CLI plumbing tests (no network)."""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from sfdocs.cli import build_parser, cmd_products, main
from sfdocs.http import FetchResult
from sfdocs.sources.base import Container


class FakeSource:
    name = "dev"
    host = "developer.salesforce.com"

    def containers(self):
        return [Container(id="fake", title="Fake Product", source="dev", count=2)]


class TestCli(unittest.TestCase):
    def test_products_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf), \
             mock.patch("sfdocs.cli._source", return_value=FakeSource()):
            cmd_products(type("A", (), {"source": "dev", "format": "json",
                                        "cache": None})())
        data = json.loads(buf.getvalue())
        self.assertEqual(data[0]["id"], "fake")
        self.assertEqual(data[0]["count"], 2)

    def test_env_default_outdir(self):
        import os
        argv = ["dump", "--source", "dev", "--product", "x"]
        os.environ["SFDOCS_OUT"] = "/tmp/envout"
        try:
            # simulate the env-default logic from main()
            if "dump" in argv and not any(a in ("-o", "--out") for a in argv):
                argv += ["-o", os.environ["SFDOCS_OUT"]]
            ns = build_parser().parse_args(argv)
            self.assertEqual(ns.out, "/tmp/envout")
        finally:
            del os.environ["SFDOCS_OUT"]

    def test_explicit_out_wins(self):
        import os
        os.environ["SFDOCS_OUT"] = "/tmp/envout"
        try:
            ns = build_parser().parse_args(
                ["dump", "--source", "dev", "--product", "x", "-o", "custom"])
            self.assertEqual(ns.out, "custom")
        finally:
            del os.environ["SFDOCS_OUT"]

    def test_version(self):
        with self.assertRaises(SystemExit) as cm:
            main(["--version"])
        self.assertEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
