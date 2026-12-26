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
            self.assertIn("include {\n    routing-1.dae\n}", text)
            self.assertNotIn("include\n{", text)
            self.assertNotIn("secrets.dae", text)
            self.assertIn("dip(224.0.0.0/3, 'ff00::/8') -> direct(must)", text)
            self.assertIn("pname(dnsmasq) -> direct(must)", text)
            self.assertIn("domain(geosite: private) -> direct(must)", text)
            self.assertIn("dip(geoip: private) && !dport(53) -> direct(must)", text)
            self.assertIn("domain(geosite: category-ads-all) -> block", text)
            self.assertIn("wan_interface: auto", text)
            self.assertIn("lan_interface: 'br-lan'", text)
            self.assertIn("log_level: error", text)
            self.assertIn("log_file: ''", text)
            self.assertIn("bootstrap_resolver: '223.5.5.5:53'", text)
            self.assertIn("store_subscribe: true", text)
            self.assertIn("udp_check_dns: '8.8.8.8:53'", text)
            self.assertIn("check_interval: 300s", text)
            self.assertIn("client_subnet: auto", text)
            self.assertIn("local: 'udp://127.0.0.1:53' -> direct", text)
            self.assertIn("qname(geosite: private) -> local", text)
            self.assertIn("qname(geosite: category-ads-all) -> reject", text)
            self.assertNotIn("qname(geosite: geolocation-!cn) -> googledns", text)
            self.assertIn("ui: 'embedded'", text)
            self.assertNotIn("clash_api", text)
            self.assertNotIn("allow_insecure", text)
            self.assertNotIn("auto_config_kernel_parameter", text)
            self.assertNotIn("disable_waiting_network", text)
            self.assertIn("cache {", text)
            self.assertNotIn("request {", text)
            self.assertIn("# subscription {", text)
            for line in text.splitlines():
                if "qname(" in line:
                    self.assertIn(")", line, line)

    def test_score_policy_and_interrupt_connections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cr.convert(FIXTURE, out, "standard", "streamlined")
            text = (out / "standard-streamlined" / "config.dae").read_text(encoding="utf-8")
            self.assertNotIn("policy: urltest", text)
            self.assertIn("policy: score", text)
            self.assertGreaterEqual(text.count("interrupt_connections: true"), 8)
            self.assertIn("\n    auto {\n        policy: score\n", text)
            self.assertIn("\n    jp {\n", text)
            jp = text.split("\n    jp {\n", 1)[1].split("\n    }", 1)[0]
            self.assertIn("policy: score", jp)
            self.assertIn("interrupt_connections: true", jp)
            proxy = text.split("\n    proxy {\n", 1)[1].split("\n    }", 1)[0]
            self.assertIn("policy: selector", proxy)
            self.assertIn("interrupt_connections: true", proxy)

    def test_streamlined_collapses_service_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cr.convert(FIXTURE, out, "standard", "streamlined")
            entry = (out / "standard-streamlined" / "config.dae").read_text(encoding="utf-8")
            routing = (out / "standard-streamlined" / "routing-1.dae").read_text(encoding="utf-8")
            self.assertIn("domain(geosite: openai) -> ai", routing)
            self.assertIn("domain(geosite: youtube) -> media", routing)
            self.assertIn("domain(geosite: steam) -> gaming", routing)
            self.assertNotIn("\n    youtube {", entry)
            self.assertIn("\n    proxy {", entry)

    def test_full_style_keeps_service_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cr.convert(FIXTURE, out, "standard", "full")
            entry = (out / "standard-full" / "config.dae").read_text(encoding="utf-8")
            routing = (out / "standard-full" / "routing-1.dae").read_text(encoding="utf-8")
            for name in ("chatgpt", "youtube", "netflix", "github", "steam", "final"):
                self.assertIn(f"\n    {name} {{", entry)
            self.assertIn("domain(geosite: openai) -> chatgpt", routing)
            fragment = next((out / "standard-full" / "rules.d").glob("custom_direct*.dae"))
            self.assertIn("keyword: synology", fragment.read_text(encoding="utf-8"))

    def test_provider_interval_is_ignored(self) -> None:
        name = cr.provider_filename(
            "clash-domain:https://cdn.jsdelivr.net/gh/Aethersailor/Custom_OpenClash_Rules@main/rule/Custom_Direct_Domain.mrs,1800"
        )
        self.assertEqual(name, "Custom_Direct_Domain.mrs")

    def test_pack_routing_files_respects_target_and_keeps_fallback_last(self) -> None:
        rules = [cr.ClashRule("DOMAIN-SUFFIX", f"host{i}.example.test") for i in range(4000)]
        lines, _ = cr.emit_rules_for_clash_rules(rules, "direct")
        packed = cr.pack_routing_files(cr.split_routing_blocks(lines), "proxy")
        self.assertGreater(len(packed), 1)
        for text in packed:
            self.assertLessEqual(cr.utf8_len(text), cr.TARGET_FILE_BYTES)
            self.assertLess(cr.utf8_len(text), cr.WEB_UI_MAX_BYTES)
        self.assertIn("fallback: proxy", packed[-1])
        self.assertNotIn("fallback:", packed[0])
        joined = "\n".join(packed)
        self.assertIn("full: host0.example.test", joined)
        self.assertIn("full: host3999.example.test", joined)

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
                variant_dir = out / variant
                config = variant_dir / "config.dae"
                self.assertTrue(config.is_file())
                self.assertTrue((variant_dir / "config.full.dae").is_file())
                routing_files = sorted(variant_dir.glob("routing-*.dae"))
                self.assertTrue(routing_files)
                self.assertIn("fallback:", routing_files[-1].read_text(encoding="utf-8"))
                for path in variant_dir.rglob("*.dae"):
                    if path.name == "config.full.dae":
                        continue
                    self.assertLess(path.stat().st_size, cr.WEB_UI_MAX_BYTES, path)
                    self.assertLessEqual(path.stat().st_size, cr.GUARD_FILE_BYTES, path)
                fragments = list((variant_dir / "rules.d").glob("custom_direct*.dae"))
                self.assertTrue(fragments)
                fragment = fragments[0].read_text(encoding="utf-8")
                self.assertIn("suffix: .example-direct.test", fragment)
                self.assertNotIn("suffix: example-direct.test", fragment.replace("suffix: .example-direct.test", ""))


if __name__ == "__main__":
    unittest.main()
