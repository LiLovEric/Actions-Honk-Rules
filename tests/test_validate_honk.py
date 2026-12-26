#!/usr/bin/env python3
"""Tests for honk validation path handling."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import validate_honk as vh  # noqa: E402


class ValidateHonkPathTests(unittest.TestCase):
    def test_relative_cli_paths_become_absolute(self) -> None:
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("bin").mkdir()
                honk = Path("bin/honk-core")
                honk.write_text("#!/bin/sh\n", encoding="utf-8")
                Path("dist").mkdir()
                Path("geodata").mkdir()
                resolved_honk, resolved_output, resolved_geodata = vh.resolve_cli_paths(
                    Path("bin/honk-core"),
                    Path("dist"),
                    Path("geodata"),
                )
                self.assertTrue(resolved_honk.is_absolute())
                self.assertTrue(resolved_output.is_absolute())
                self.assertTrue(resolved_geodata.is_absolute())
                self.assertEqual(resolved_honk, (Path(tmp) / "bin" / "honk-core").resolve())
                self.assertEqual(resolved_output, (Path(tmp) / "dist").resolve())
                self.assertEqual(resolved_geodata, (Path(tmp) / "geodata").resolve())
            finally:
                os.chdir(cwd)

    def test_run_honk_resolves_relative_binary_before_chdir(self) -> None:
        candidates = [
            Path("/tmp/honk-probe/honk-core"),
            Path("/tmp/honk-bin/honk-core-v0.1.0-beta.8-x86_64-unknown-linux-musl-full/honk-core"),
            ROOT / ".toolchain" / "honk" / "honk-core",
        ]
        honk = next((path for path in candidates if path.is_file()), None)
        geodata = Path("/tmp/geodata")
        if honk is None or not (geodata / "geosite.dat").is_file():
            self.skipTest("local honk binary or geodata is not available")

        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            rel_honk = Path("rel-honk-core")
            os.symlink(honk, work / rel_honk)
            os.chdir(work)
            try:
                config = work / "config.dae"
                config.write_text(
                    "\n".join(
                        [
                            "global {",
                            "    wan_interface: auto",
                            "    nfqueue_enable: false",
                            f"    data_dir: '{work / 'data'}'",
                            "}",
                            "node {",
                            "    placeholder: 'socks5://127.0.0.1:1080'",
                            "}",
                            "group {",
                            "    proxy {",
                            "        filter: name('placeholder')",
                            "        policy: selector",
                            "    }",
                            "}",
                            "routing {",
                            "    fallback: proxy",
                            "}",
                            "",
                        ]
                    ),
                    encoding="utf-8",
                )
                (work / "data").mkdir()
                vh.copy_geodata(geodata, work)
                output = vh.run_honk(rel_honk, Path("config.dae"), Path("."))
                self.assertIn("honk-core is running.", output)
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
