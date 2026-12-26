#!/usr/bin/env python3
"""Unit tests for the OpenClash -> honk converter."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import convert_rules as cr  # noqa: E402


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "upstream"


class ConvertRulesTests(unittest.TestCase):
    def test_domain_suffix_uses_full_and_dotted_suffix(self) -> None:
        kind, args = cr.rule_to_matchers(cr.ClashRule("DOMAIN-SUFFIX", "example.com"))
        self.assertEqual(kind, "domain")
        self.assertEqual(args, ["full: example.com", "suffix: .example.com"])

    def test_strips_no_resolve(self) -> None:
        rule = cr.parse_clash_rule("IP-CIDR,1.2.3.4/32,no-resolve")
        self.assertIsNotNone(rule)
        assert rule is not None
        self.assertEqual(rule.rtype, "IP-CIDR")
        self.assertEqual(rule.value, "1.2.3.4/32")
        kind, args = cr.rule_to_matchers(rule)
        self.assertEqual((kind, args), ("dip", ["1.2.3.4/32"]))

    def test_region_filters_are_rust_regex_safe(self) -> None:
        for name, pattern in cr.REGION_FILTERS.items():
            self.assertIsNone(cr.LOOKAROUND_RE.search(pattern), name)
            self.assertNotIn("(?<!", pattern)
            self.assertNotIn("(?!", pattern)
            self.assertNotIn("(?=", pattern)

    def test_include_opener_stays_on_same_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cr.convert(FIXTURE, out, "standard", "full")
            text = (out / "standard-full" / "config.dae").read_text(encoding="utf-8")
            self.assertIn("include {\n    secrets.dae\n}", text)
            self.assertNotIn("include\n{", text)
            self.assertIn("domain(geosite: private) -> direct(must)", text)
            self.assertIn("dip(geoip: private) -> direct(must)", text)
            self.assertIn("wan_interface: auto", text)
            self.assertIn("lan_interface: 'br-lan'", text)
            self.assertIn("bootstrap_resolver: '223.5.5.5:53'", text)
            self.assertIn("store_subscribe: true", text)
            self.assertIn("cache {", text)
            self.assertNotIn("request {", text)
            for line in text.splitlines():
                if "qname(" in line:
                    self.assertIn(")", line, line)

    def test_streamlined_collapses_service_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cr.convert(FIXTURE, out, "standard", "streamlined")
            text = (out / "standard-streamlined" / "config.dae").read_text(encoding="utf-8")
            self.assertIn("domain(geosite: openai) -> ai", text)
            self.assertIn("domain(geosite: youtube) -> media", text)
            self.assertIn("domain(geosite: steam) -> gaming", text)
            self.assertNotIn("\n    youtube {", text)
            self.assertIn("\n    proxy {", text)

    def test_full_style_keeps_service_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cr.convert(FIXTURE, out, "standard", "full")
            text = (out / "standard-full" / "config.dae").read_text(encoding="utf-8")
            for name in ("chatgpt", "youtube", "netflix", "github", "steam", "final"):
                self.assertIn(f"\n    {name} {{", text)
            self.assertIn("domain(geosite: openai) -> chatgpt", text)
            self.assertIn("keyword: synology", text)

    def test_provider_interval_is_ignored(self) -> None:
        name = cr.provider_filename(
            "clash-domain:https://cdn.jsdelivr.net/gh/Aethersailor/Custom_OpenClash_Rules@main/rule/Custom_Direct_Domain.mrs,1800"
        )
        self.assertEqual(name, "Custom_Direct_Domain.mrs")

    def test_all_six_variants_and_fragments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            summary = cr.convert(FIXTURE, out, "all", "both")
            names = [item["name"] for item in summary["variants"]]
            self.assertEqual(
                names,
                [
                    "standard-streamlined",
                    "standard-full",
                    "lite-streamlined",
                    "lite-full",
                    "full-streamlined",
                    "full-full",
                ],
            )
            for variant in names:
                self.assertTrue((out / variant / "config.dae").is_file())
                self.assertTrue((out / variant / "rules.d" / "custom_direct.dae").is_file())
                fragment = (out / variant / "rules.d" / "custom_direct.dae").read_text(encoding="utf-8")
                self.assertIn("suffix: .example-direct.test", fragment)
                self.assertNotIn("suffix: example-direct.test", fragment.replace("suffix: .example-direct.test", ""))


if __name__ == "__main__":
    unittest.main()
