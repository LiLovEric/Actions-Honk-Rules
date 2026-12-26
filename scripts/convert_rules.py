#!/usr/bin/env python3
"""Convert Aethersailor Custom_OpenClash_Rules templates into honk/dae configs."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

TEMPLATES = {
    "standard": "cfg/Custom_Clash.ini",
    "lite": "cfg/Custom_Clash_Lite.ini",
    "full": "cfg/Custom_Clash_Full.ini",
}

TEMPLATE_LABELS = {
    "standard": "標準版",
    "lite": "輕量版",
    "full": "重度分流版",
}

GROUP_STYLES = ("streamlined", "full")

REGION_GROUPS = ("hk", "us", "jp", "sg", "tw", "kr")

# Clash PCRE lookaround is invalid in Rust regex. These patterns are verified
# against honk's regex crate: (?i) plus explicit boundaries, no lookbehind.
REGION_FILTERS = {
    "hk": r"(?i)(香港|港|hong ?kong|九龙|kowloon|新界|沙田|荃湾|葵涌|(^|[^a-z0-9])(hk|hkg)([^a-z0-9]|$))",
    "us": r"(?i)(美国|美國|美|波特兰|达拉斯|俄勒冈|俄勒岡|凤凰城|费利蒙|硅谷|拉斯维加斯|洛杉矶|圣何塞|圣克拉拉|西雅图|芝加哥|纽约|纽纽|亚特兰大|迈阿密|华盛顿|united ?states|america|(^|[^a-z0-9])(us|usa|jfk|ewr|iad|atl|ord|mia|nyc|lax|sfo|sea|dfw|sjc)([^a-z0-9]|$))",
    "jp": r"(?i)(日本|川日|东京|大阪|泉日|埼玉|沪日|深日|japan|关西|kansai|(^|[^a-z0-9-])日([^a-z0-9]|$)|(^|[^a-z0-9])(jp|jpn|nrt|hnd|kix|tyo|osa)([^a-z0-9]|$))",
    "sg": r"(?i)(新加坡|狮城|singapore|(^|[^a-z0-9隆])坡([^a-z0-9]|$)|(^|[^a-z0-9])(sg|sin)([^a-z0-9]|$))",
    "tw": r"(?i)(台湾|台灣|台|臺|新北|彰化|taiwan|(^|[^a-z0-9])(tw|twn|tpe|roc)([^a-z0-9]|$))",
    "kr": r"(?i)(韩国|韓國|korea|首尔|韩|韓|春川|chuncheon|(^|[^a-z0-9])(kr|kor|icn)([^a-z0-9]|$))",
}

# Clash group title -> ASCII honk group. DIRECT/REJECT stay builtin.
CLASH_GROUP_ASCII = {
    "🎯 全球直连": "direct",
    "🚀 手动选择": "proxy",
    "♻️ 自动选择": "auto",
    "💬 即时通讯": "messaging",
    "🌐 社交媒体": "social",
    "🚀 GitHub": "github",
    "🤖 ChatGPT": "chatgpt",
    "🤖 AI服务": "ai",
    "🤖 国外AI服务": "ai",
    "🤖 国内AI服务": "aicn",
    "🎶 TikTok": "tiktok",
    "📹 YouTube": "youtube",
    "🎥 Netflix": "netflix",
    "🎥 DisneyPlus": "disney",
    "🎥 HBO": "hbo",
    "🎥 PrimeVideo": "primevideo",
    "🎥 AppleTV+": "appletv",
    "🎥 Emby": "emby",
    "🎻 Spotify": "spotify",
    "📺 Bahamut": "bahamut",
    "🌎 国外媒体": "media",
    "🛒 国外电商": "ecommerce",
    "📢 谷歌FCM": "googlefcm",
    "🇬 谷歌服务": "google",
    "🍎 苹果服务": "apple",
    "Ⓜ️ 微软服务": "microsoft",
    "🎮 游戏平台": "games",
    "🎮 Steam": "steam",
    "🚀 测速工具": "speedtest",
    "🐟 漏网之鱼": "final",
    "🔀 非标端口": "nonstandard",
    "📹 Zoom": "zoom",
    "📞 Talkatone": "talkatone",
    "📨 Telegram": "telegram",
    "🎧 Discord": "discord",
    "🤖 Grok": "grok",
    "🤖 Copilot": "copilot",
    "🤖 Claude": "claude",
    "🤖 Gemini": "gemini",
    "💾 OneDrive": "onedrive",
    "📦 容器服务": "docker",
    "💻 开发者服务": "dev",
    "📚 学术资源": "scholar",
    "📰 新闻资讯": "news",
    "⏬ PT站点": "pt",
    "💳 PayPal": "paypal",
    "🪙 加密货币": "crypto",
    "🌍 国外域名": "overseas",
    "🇭🇰 香港节点": "hk",
    "🇺🇸 美国节点": "us",
    "🇯🇵 日本节点": "jp",
    "🇸🇬 新加坡节点": "sg",
    "🇼🇸 台湾节点": "tw",
    "🇹🇼 台湾节点": "tw",
    "🇰🇷 韩国节点": "kr",
    "DIRECT": "direct",
    "REJECT": "block",
    "REJECT-DROP": "block",
}

GROUP_COMMENTS = {
    "proxy": "手動選擇",
    "auto": "自動選擇",
    "directout": "全球直連（可選出站）",
    "messaging": "即時通訊",
    "social": "社交媒體",
    "github": "GitHub",
    "chatgpt": "ChatGPT",
    "ai": "AI 服務",
    "aicn": "國內 AI 服務",
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "netflix": "Netflix",
    "disney": "DisneyPlus",
    "hbo": "HBO",
    "primevideo": "PrimeVideo",
    "appletv": "AppleTV+",
    "emby": "Emby",
    "spotify": "Spotify",
    "bahamut": "Bahamut",
    "media": "國外媒體",
    "ecommerce": "國外電商",
    "googlefcm": "谷歌 FCM",
    "google": "谷歌服務",
    "apple": "蘋果服務",
    "microsoft": "微軟服務",
    "games": "遊戲平台",
    "steam": "Steam",
    "speedtest": "測速工具",
    "final": "漏網之魚",
    "nonstandard": "非標端口",
    "zoom": "Zoom",
    "talkatone": "Talkatone",
    "telegram": "Telegram",
    "discord": "Discord",
    "grok": "Grok",
    "copilot": "Copilot",
    "claude": "Claude",
    "gemini": "Gemini",
    "onedrive": "OneDrive",
    "docker": "容器服務",
    "dev": "開發者服務",
    "scholar": "學術資源",
    "news": "新聞資訊",
    "pt": "PT 站點",
    "paypal": "PayPal",
    "crypto": "加密貨幣",
    "overseas": "國外域名",
    "gaming": "遊戲",
    "hk": "香港節點",
    "us": "美國節點",
    "jp": "日本節點",
    "sg": "新加坡節點",
    "tw": "台灣節點",
    "kr": "韓國節點",
}

STREAMLINED_MAP = {
    "direct": "direct",
    "block": "block",
    "proxy": "proxy",
    "auto": "auto",
    "final": "proxy",
    "nonstandard": "proxy",
    "chatgpt": "ai",
    "ai": "ai",
    "aicn": "ai",
    "grok": "ai",
    "copilot": "ai",
    "claude": "ai",
    "gemini": "ai",
    "tiktok": "media",
    "youtube": "media",
    "netflix": "media",
    "disney": "media",
    "hbo": "media",
    "primevideo": "media",
    "appletv": "media",
    "emby": "media",
    "spotify": "media",
    "bahamut": "media",
    "media": "media",
    "news": "media",
    "steam": "gaming",
    "games": "gaming",
    "gaming": "gaming",
}

# Remote provider filename -> local source + subset.
PROVIDER_SOURCES = {
    # Domain providers are generated from .list files; convert the canonical
    # list so DOMAIN-KEYWORD / DOMAIN-REGEX entries are not dropped.
    "Custom_Direct_Domain.mrs": ("rule/Custom_Direct.list", "list-domain"),
    "Custom_Direct_Classical_IP.yaml": ("rule/Custom_Direct_Classical_IP.yaml", "classical-yaml"),
    "Custom_Direct.list": ("rule/Custom_Direct.list", "list"),
    "Custom_Proxy_Domain.mrs": ("rule/Custom_Proxy.list", "list-domain"),
    "Custom_Proxy_Classical_IP.yaml": ("rule/Custom_Proxy_Classical_IP.yaml", "classical-yaml"),
    "Custom_Proxy.list": ("rule/Custom_Proxy.list", "list"),
    "Steam_CDN_Domain.mrs": ("rule/Steam_CDN.list", "list-domain"),
    "Steam_CDN_Classical_IP.yaml": ("rule/Steam_CDN_Classical_IP.yaml", "classical-yaml"),
    "Steam_CDN_Classical.yaml": ("rule/Steam_CDN_Classical.yaml", "classical-yaml"),
    "Steam_CDN.list": ("rule/Steam_CDN.list", "list"),
    "Game_Download_CDN_Domain.mrs": ("rule/Game_Download_CDN.list", "list-domain"),
    "Game_Download_CDN_Classical_IP.yaml": ("rule/Game_Download_CDN_Classical_IP.yaml", "classical-yaml"),
    "Game_Download_CDN.list": ("rule/Game_Download_CDN.list", "list"),
    "Custom_Port_Direct.yaml": ("rule/Custom_Port_Direct.yaml", "classical-yaml"),
}

FRAGMENT_SOURCES = {
    "custom_direct.dae": ("rule/Custom_Direct.list", "list"),
    "custom_proxy.dae": ("rule/Custom_Proxy.list", "list"),
    "steam_cdn.dae": ("rule/Steam_CDN.list", "list"),
    "game_download_cdn.dae": ("rule/Game_Download_CDN.list", "list"),
    "custom_port_direct.dae": ("rule/Custom_Port_Direct.yaml", "classical-yaml"),
}

LOOKAROUND_RE = re.compile(r"\(\?<?[=!]")
DOMAIN_RULE_TYPES = {
    "DOMAIN",
    "DOMAIN-SUFFIX",
    "DOMAIN-KEYWORD",
    "DOMAIN-REGEX",
    "GEOSITE",
}
IP_RULE_TYPES = {"IP-CIDR", "IP-CIDR6", "GEOIP"}
PORT_RULE_TYPES = {"DST-PORT", "SRC-PORT"}

# Honk native API / web UI rejects a single source write over 61,440 bytes.
WEB_UI_MAX_BYTES = 61_440
TARGET_FILE_BYTES = 45_000
GUARD_FILE_BYTES = 55_000


@dataclass
class ClashRule:
    rtype: str
    value: str
    extra: str = ""


@dataclass
class Ruleset:
    clash_group: str
    kind: str
    payload: str
    comment: str = ""


@dataclass
class Template:
    name: str
    path: Path
    rulesets: list[Ruleset] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)


@dataclass
class ConvertStats:
    template: str
    style: str
    routing_rules: int = 0
    source_rules: int = 0
    groups: int = 0


def die(message: str) -> None:
    raise SystemExit(message)


def strip_comment(line: str) -> str:
    if "#" not in line:
        return line.rstrip()
    in_quote = False
    quote = ""
    out = []
    for ch in line:
        if ch in ("'", '"'):
            if not in_quote:
                in_quote = True
                quote = ch
            elif quote == ch:
                in_quote = False
        if ch == "#" and not in_quote:
            break
        out.append(ch)
    return "".join(out).rstrip()


def parse_clash_rule(raw: str) -> ClashRule | None:
    text = raw.strip().strip("'\"")
    if not text or text.startswith("#"):
        return None
    parts = [p.strip() for p in text.split(",")]
    rtype = parts[0].upper()
    if rtype in {"FINAL", "MATCH"}:
        return ClashRule(rtype, "")
    if len(parts) < 2:
        return None
    extra = ""
    value = parts[1]
    if len(parts) >= 3:
        extra = parts[-1]
        if extra.lower() == "no-resolve":
            value = ",".join(parts[1:-1])
        else:
            value = ",".join(parts[1:])
            extra = ""
    return ClashRule(rtype, value, extra)


def parse_list_file(path: Path) -> list[ClashRule]:
    rules: list[ClashRule] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = strip_comment(line).strip()
        if not stripped or stripped.startswith("#"):
            continue
        rule = parse_clash_rule(stripped)
        if rule:
            rules.append(rule)
    return rules


def parse_classical_yaml(path: Path) -> list[ClashRule]:
    rules: list[ClashRule] = []
    in_payload = False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("payload:"):
            in_payload = True
            continue
        if not in_payload:
            continue
        if not stripped.startswith("- "):
            continue
        rule = parse_clash_rule(stripped[2:])
        if rule:
            rules.append(rule)
    return rules


def parse_domain_yaml(path: Path) -> list[ClashRule]:
    rules: list[ClashRule] = []
    in_payload = False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("payload:"):
            in_payload = True
            continue
        if not in_payload or not stripped.startswith("- "):
            continue
        value = stripped[2:].strip().strip("'\"")
        if not value:
            continue
        if value.startswith("+."):
            rules.append(ClashRule("DOMAIN-SUFFIX", value[2:]))
        elif value.startswith("."):
            rules.append(ClashRule("DOMAIN-SUFFIX", value[1:]))
        else:
            rules.append(ClashRule("DOMAIN", value))
    return rules


def load_source_rules(upstream: Path, rel: str, kind: str) -> list[ClashRule]:
    path = upstream / rel
    if not path.is_file():
        die(f"missing rule source: {path}")
    if kind == "list":
        return parse_list_file(path)
    if kind == "list-domain":
        return [rule for rule in parse_list_file(path) if rule.rtype in DOMAIN_RULE_TYPES]
    if kind == "list-ipport":
        return [rule for rule in parse_list_file(path) if rule.rtype in IP_RULE_TYPES | PORT_RULE_TYPES]
    if kind == "classical-yaml":
        return parse_classical_yaml(path)
    if kind == "domain-yaml":
        return parse_domain_yaml(path)
    die(f"unknown source kind: {kind}")
    return []


def parse_template(path: Path, name: str) -> Template:
    tmpl = Template(name=name, path=path)
    pending_comment = ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(";"):
            pending_comment = line[1:].strip()
            continue
        if line.startswith("ruleset="):
            body = line[len("ruleset=") :]
            group, _, rest = body.partition(",")
            tmpl.rulesets.append(
                Ruleset(
                    clash_group=group.strip(),
                    kind="",
                    payload=rest.strip(),
                    comment=pending_comment,
                )
            )
            pending_comment = ""
            continue
        if line.startswith("custom_proxy_group="):
            body = line[len("custom_proxy_group=") :]
            group = body.split("`", 1)[0].strip()
            tmpl.groups.append(group)
            pending_comment = ""
            continue
        pending_comment = ""
    return tmpl


def provider_filename(payload: str) -> str | None:
    if "://" not in payload:
        return None
    url = payload
    if payload.startswith("clash-domain:") or payload.startswith("clash-classic:"):
        url = payload.split(":", 1)[1]
    url = url.split(",", 1)[0]
    parsed = urlparse(url)
    name = Path(parsed.path).name
    return name or None


def classify_ruleset(payload: str) -> tuple[str, str]:
    if payload.startswith("[]GEOSITE,"):
        return "geosite", payload.split(",", 1)[1]
    if payload.startswith("[]GEOIP,"):
        value = payload.split(",", 1)[1]
        value = value.replace(",no-resolve", "")
        return "geoip", value
    if payload.startswith("[]FINAL") or payload == "[]FINAL":
        return "final", ""
    filename = provider_filename(payload)
    if filename:
        return "provider", filename
    die(f"unsupported ruleset payload: {payload}")
    return "", ""


def chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def dae_quote(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_.:/@+-]+", value):
        return value
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def suffix_matchers(domain: str) -> list[str]:
    host = domain.strip().lstrip(".").lower()
    if not host:
        die("empty DOMAIN-SUFFIX")
    return [f"full: {dae_quote(host)}", f"suffix: {dae_quote('.' + host)}"]


def rule_to_matchers(rule: ClashRule) -> tuple[str, list[str]]:
    rtype = rule.rtype
    value = rule.value.strip()
    if rtype == "DOMAIN":
        return "domain", [f"full: {dae_quote(value.lower())}"]
    if rtype == "DOMAIN-SUFFIX":
        return "domain", suffix_matchers(value)
    if rtype == "DOMAIN-KEYWORD":
        return "domain", [f"keyword: {dae_quote(value)}"]
    if rtype == "DOMAIN-REGEX":
        if LOOKAROUND_RE.search(value):
            die(f"DOMAIN-REGEX uses unsupported lookaround: {value}")
        return "domain", [f"regex: {dae_quote(value)}"]
    if rtype == "GEOSITE":
        return "domain", [f"geosite: {value.lower()}"]
    if rtype in {"IP-CIDR", "IP-CIDR6"}:
        return "dip", [value]
    if rtype == "GEOIP":
        return "dip", [f"geoip: {value.lower()}"]
    if rtype == "DST-PORT":
        return "dport", [value]
    if rtype == "SRC-PORT":
        return "sport", [value]
    die(f"unsupported clash rule type: {rtype},{value}")
    return "", []


def resolve_outbound(clash_group: str, style: str) -> str:
    ascii_name = CLASH_GROUP_ASCII.get(clash_group)
    if ascii_name is None:
        die(f"unmapped clash group: {clash_group}")
    if style == "streamlined":
        return STREAMLINED_MAP.get(ascii_name, "proxy" if ascii_name not in REGION_GROUPS else ascii_name)
    if ascii_name == "direct":
        return "direct"
    if ascii_name == "block":
        return "block"
    return ascii_name


def utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def format_rule(matcher: str, args: list[str], outbound: str, must: bool = False) -> str:
    target = f"{outbound}(must)" if must else outbound
    if len(args) == 1:
        return f"    {matcher}({args[0]}) -> {target}"
    inner = ",\n        ".join(args)
    return f"    {matcher}(\n        {inner}\n    ) -> {target}"


def emit_rules_for_clash_rules(
    rules: Iterable[ClashRule],
    outbound: str,
    must: bool = False,
    max_rule_bytes: int = TARGET_FILE_BYTES - 256,
) -> tuple[list[str], int]:
    lines: list[str] = []
    count = 0
    batch_kind = ""
    batch_args: list[str] = []

    def flush() -> None:
        nonlocal batch_kind, batch_args
        if batch_kind and batch_args:
            lines.append(format_rule(batch_kind, batch_args, outbound, must=must))
        batch_kind = ""
        batch_args = []

    for rule in rules:
        kind, args = rule_to_matchers(rule)
        count += 1
        if kind == batch_kind and kind in {"domain", "dip"}:
            candidate = batch_args + args
            if utf8_len(format_rule(kind, candidate, outbound, must=must)) > max_rule_bytes:
                flush()
                batch_kind = kind
                batch_args = list(args)
            else:
                batch_args = candidate
            continue
        flush()
        if kind in {"domain", "dip"}:
            batch_kind = kind
            batch_args = list(args)
        else:
            lines.append(format_rule(kind, args, outbound, must=must))
    flush()
    return lines, count


def split_matcher_args(inner: str) -> list[str]:
    args: list[str] = []
    buf: list[str] = []
    quote = ""
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in {"'", '"'}:
            quote = ch
            buf.append(ch)
            continue
        if ch == ",":
            item = "".join(buf).strip()
            if item:
                args.append(item)
            buf = []
            continue
        buf.append(ch)
    item = "".join(buf).strip()
    if item:
        args.append(item)
    return args


def wrap_routing(body_lines: list[str], header_comments: list[str] | None = None) -> str:
    lines: list[str] = []
    if header_comments:
        lines.extend(header_comments)
        lines.append("")
    lines.append("routing {")
    lines.extend(body_lines)
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def split_routing_blocks(lines: list[str]) -> list[str]:
    """Group comments with the following rule so packing never splits a statement."""
    blocks: list[str] = []
    pending: list[str] = []
    buf: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not buf and (not stripped or stripped.startswith("#")):
            pending.append(line)
            continue
        buf.append(line)
        if " -> " in line or stripped.startswith("fallback:"):
            block_lines = pending + buf
            blocks.append("\n".join(block_lines))
            pending = []
            buf = []
    if buf:
        blocks.append("\n".join(pending + buf))
    elif pending:
        blocks.append("\n".join(pending))
    return blocks


def split_oversized_rule_block(block: str, max_bytes: int) -> list[str]:
    if utf8_len(block) <= max_bytes:
        return [block]
    lines = block.splitlines()
    rule_idx = next((i for i, line in enumerate(lines) if " -> " in line or line.strip().endswith("(")), None)
    if rule_idx is None:
        return [block]
    prefix = lines[:rule_idx]
    rule_lines = lines[rule_idx:]
    first = rule_lines[0].strip()
    matcher = first.split("(", 1)[0]
    if matcher not in {"domain", "dip"}:
        return [block]
    joined = "\n".join(rule_lines)
    if "->" not in joined:
        return [block]
    left, _, right = joined.partition("->")
    outbound = right.strip()
    inner = left.split("(", 1)[1]
    inner = inner.rsplit(")", 1)[0]
    args = split_matcher_args(inner)
    if len(args) <= 1:
        return [block]
    chunks: list[str] = []
    current: list[str] = []
    must = outbound.endswith("(must)")
    outbound_name = outbound[: -len("(must)")] if must else outbound
    for arg in args:
        candidate = current + [arg]
        rendered = format_rule(matcher, candidate, outbound_name, must=must)
        trial = "\n".join(prefix + [rendered]) if not chunks else rendered
        if current and utf8_len(trial) > max_bytes:
            rendered_current = format_rule(matcher, current, outbound_name, must=must)
            chunks.append("\n".join((prefix if not chunks else []) + [rendered_current]))
            current = [arg]
        else:
            current = candidate
    if current:
        rendered_current = format_rule(matcher, current, outbound_name, must=must)
        chunks.append("\n".join((prefix if not chunks else []) + [rendered_current]))
    return chunks or [block]


def pack_routing_files(
    blocks: list[str],
    fallback: str | None,
    target_bytes: int = TARGET_FILE_BYTES,
    header_comments: list[str] | None = None,
) -> list[str]:
    expanded: list[str] = []
    max_block = target_bytes - 128
    for block in blocks:
        expanded.extend(split_oversized_rule_block(block, max_block))

    files: list[list[str]] = []
    current: list[str] = []

    def body_size(body: list[str], with_fallback: bool) -> int:
        lines = list(body)
        if with_fallback and fallback is not None:
            lines.append(f"    fallback: {fallback}")
        comments = header_comments if not files else None
        return utf8_len(wrap_routing(lines, comments))

    for block in expanded:
        block_lines = block.splitlines()
        if current and body_size(current + block_lines, with_fallback=False) > target_bytes:
            files.append(current)
            current = block_lines
        else:
            current.extend(block_lines)
    if fallback is not None:
        if current and body_size(current, with_fallback=True) > target_bytes:
            files.append(current)
            current = []
        files.append(current)
        packed = []
        for idx, body in enumerate(files):
            comments = header_comments if idx == 0 else None
            lines = list(body)
            if idx == len(files) - 1:
                lines.append(f"    fallback: {fallback}")
            packed.append(wrap_routing(lines, comments))
        return packed or [wrap_routing([f"    fallback: {fallback}"], header_comments)]

    if current:
        files.append(current)
    packed = []
    for idx, body in enumerate(files or [[]]):
        comments = header_comments if idx == 0 else None
        packed.append(wrap_routing(body, comments))
    return packed


def assert_file_budget(path: Path, text: str) -> None:
    size = utf8_len(text)
    if size >= WEB_UI_MAX_BYTES:
        die(f"{path} is {size} bytes; Honk web UI limit is {WEB_UI_MAX_BYTES}")
    if size > GUARD_FILE_BYTES:
        die(f"{path} is {size} bytes; exceeds recommended guard {GUARD_FILE_BYTES}")


def collect_template_groups(tmpl: Template, style: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    def add(name: str) -> None:
        if name in {"direct", "block"}:
            return
        if name not in seen:
            seen.add(name)
            names.append(name)

    add("proxy")
    add("auto")
    add("directout")
    for region in REGION_GROUPS:
        add(region)
    if style == "streamlined":
        for extra in ("ai", "media", "gaming"):
            add(extra)
        return names

    for clash_group in tmpl.groups:
        ascii_name = CLASH_GROUP_ASCII.get(clash_group)
        if ascii_name:
            add(ascii_name)
    for ruleset in tmpl.rulesets:
        ascii_name = CLASH_GROUP_ASCII.get(ruleset.clash_group)
        if ascii_name:
            add(ascii_name)
    return names


def emit_groups(tmpl: Template, style: str) -> str:
    names = collect_template_groups(tmpl, style)
    nested = ["auto", *REGION_GROUPS, "proxy"]
    lines = ["group {"]
    lines.append("    # 手動選擇：可切換自動、地區組與全部節點")
    lines.append("    proxy {")
    lines.append("        filter: name(regex: '.')")
    lines.append(f"        filter: group({', '.join(['auto', *REGION_GROUPS])})")
    lines.append("        policy: selector")
    lines.append("        default: auto")
    lines.append("        interrupt_connections: true")
    lines.append("    }")
    lines.append("")
    lines.append("    # 自動選擇：綜合評分，切換後斷開舊連線")
    lines.append("    auto {")
    lines.append("        policy: score")
    lines.append("        check_url: 'https://www.gstatic.com/generate_204'")
    lines.append("        interrupt_connections: true")
    lines.append("    }")
    lines.append("")
    lines.append("    # 全球直連可選出站，供策略組引用")
    lines.append("    directout {")
    lines.append("        filter: name(direct)")
    lines.append("        policy: selector")
    lines.append("        default: direct")
    lines.append("        interrupt_connections: true")
    lines.append("    }")

    for region in REGION_GROUPS:
        pattern = REGION_FILTERS[region]
        if LOOKAROUND_RE.search(pattern):
            die(f"region filter for {region} still contains lookaround")
        lines.append("")
        lines.append(f"    # {GROUP_COMMENTS[region]}")
        lines.append(f"    {region} {{")
        lines.append(f"        filter: name(regex: {dae_quote(pattern)})")
        lines.append("        policy: score")
        lines.append("        check_url: 'https://www.gstatic.com/generate_204'")
        lines.append("        interrupt_connections: true")
        lines.append("        final: proxy")
        lines.append("    }")

    service_names = [n for n in names if n not in {"proxy", "auto", "directout", *REGION_GROUPS}]
    for name in service_names:
        comment = GROUP_COMMENTS.get(name, name)
        lines.append("")
        lines.append(f"    # {comment}")
        lines.append(f"    {name} {{")
        members = ["proxy", "auto", *REGION_GROUPS]
        clash_titles = [g for g, ascii_name in CLASH_GROUP_ASCII.items() if ascii_name == name]
        include_direct = False
        if style == "full":
            raw = tmpl.path.read_text(encoding="utf-8")
            for title in clash_titles:
                for line in raw.splitlines():
                    if line.startswith("custom_proxy_group=") and line.split("=", 1)[1].startswith(title + "`"):
                        if "全球直连" in line or "DIRECT" in line:
                            include_direct = True
        default = "proxy"
        first_direct = False
        if style == "full":
            raw = tmpl.path.read_text(encoding="utf-8")
            for title in clash_titles:
                for line in raw.splitlines():
                    if line.startswith("custom_proxy_group=") and line.split("=", 1)[1].startswith(title + "`"):
                        parts = line.split("`")
                        if len(parts) >= 3 and ("全球直连" in parts[2] or "DIRECT" in parts[2]):
                            first_direct = True
        if name == "nonstandard":
            members = ["final", "directout"] if style == "full" else ["proxy", "directout"]
            default = "final" if style == "full" else "proxy"
        elif name == "bahamut":
            members = ["tw", "hk", "proxy", "directout"]
            default = "tw"
        elif include_direct:
            members = ["directout", *members]
            if first_direct:
                default = "directout"
        lines.append(f"        filter: group({', '.join(members)})")
        lines.append("        policy: selector")
        lines.append(f"        default: {default}")
        lines.append("        interrupt_connections: true")
        lines.append("    }")
    lines.append("}")
    return "\n".join(lines)


def emit_dns(direct_qnames: list[str], proxy_qnames: list[str]) -> str:
    lines = [
        "dns {",
        "    use_host: true",
        "    ipversion_prefer: 4",
        "    client_subnet: auto",
        "    cache {",
        "        size: 10000",
        "    }",
        "    upstream {",
        "        alidns: 'udp://223.5.5.5:53' -> direct",
        "        dnspod: 'udp://119.29.29.29:53' -> direct",
        "        googledns: 'https://dns.google/dns-query' -> proxy",
        "        local: 'udp://127.0.0.1:53' -> direct",
        "    }",
        "    resolver {",
        "        cn_direct {",
        "            upstream: fallback(alidns, dnspod, wait: 150ms)",
        "            ttl: 60..600",
        "        }",
        "        smart_cn: fallback(cn_direct, googledns, accept: resp_ip(geoip: cn))",
        "    }",
        "    routing {",
        "        qtype(https, svcb) -> reject(nodata)",
        "        qname(geosite: private) -> local",
        "        qname(geosite: category-ads-all) -> reject",
    ]
    # honk DNS matchers cannot span physical lines.
    for chunk in chunked(direct_qnames, 40):
        lines.append(f"        qname({', '.join(chunk)}) -> cn_direct")
    for chunk in chunked(proxy_qnames, 40):
        lines.append(f"        qname({', '.join(chunk)}) -> googledns")
    lines.extend(
        [
            "        qname(geosite: cn) -> cn_direct",
            "        fallback: smart_cn",
            "    }",
            "}",
        ]
    )
    return "\n".join(lines)


def collect_dns_qnames(rules: list[ClashRule]) -> list[str]:
    qnames: list[str] = []
    for rule in rules:
        if rule.rtype == "DOMAIN":
            qnames.append(f"full: {dae_quote(rule.value.lower())}")
        elif rule.rtype == "DOMAIN-SUFFIX":
            qnames.extend(suffix_matchers(rule.value))
        elif rule.rtype == "DOMAIN-KEYWORD":
            qnames.append(f"keyword: {dae_quote(rule.value)}")
        elif rule.rtype == "GEOSITE":
            qnames.append(f"geosite: {rule.value.lower()}")
    # Keep DNS blocks bounded; geosite covers the bulk of split DNS.
    return qnames[:400]


def convert_ruleset(
    upstream: Path, ruleset: Ruleset, style: str
) -> tuple[list[str], int, list[ClashRule]]:
    kind, payload = classify_ruleset(ruleset.payload)
    outbound = resolve_outbound(ruleset.clash_group, style)
    must = outbound == "direct" and kind in {"geosite", "geoip"} and payload.lower() == "private"
    header = []
    if ruleset.comment:
        header.append(f"    # {ruleset.comment}")
    if kind == "geosite":
        line = format_rule("domain", [f"geosite: {payload.lower()}"], outbound, must=must)
        return header + [line], 1, [ClashRule("GEOSITE", payload)]
    if kind == "geoip":
        line = format_rule("dip", [f"geoip: {payload.lower()}"], outbound, must=must)
        return header + [line], 1, [ClashRule("GEOIP", payload)]
    if kind == "final":
        return header, 0, []
    if kind == "provider":
        if payload not in PROVIDER_SOURCES:
            die(f"unmapped provider file: {payload}")
        rel, source_kind = PROVIDER_SOURCES[payload]
        rules = load_source_rules(upstream, rel, source_kind)
        body, count = emit_rules_for_clash_rules(rules, outbound)
        return header + body, count, rules
    die(f"unhandled ruleset kind: {kind}")
    return [], 0, []


HEADER_ROUTING = [
    "    dip(224.0.0.0/3, 'ff00::/8') -> direct(must)",
    "    pname(dnsmasq) -> direct(must)",
    "    domain(geosite: private) -> direct(must)",
    "    dip(geoip: private) && !dport(53) -> direct(must)",
    "    domain(geosite: category-ads-all) -> block",
]


def emit_global() -> str:
    return "\n".join(
        [
            "global {",
            "    wan_interface: auto",
            "    lan_interface: 'br-lan'",
            "    log_level: error",
            "    log_file: ''",
            "    data_dir: '/etc/honk/data'",
            "    dial_mode: domain++",
            "    bootstrap_resolver: '223.5.5.5:53'",
            "    store_subscribe: true",
            "    nfqueue_enable: true",
            "    tcp_check_url: 'https://www.gstatic.com/generate_204'",
            "    tcp_check_http_method: HEAD",
            "    udp_check_dns: '8.8.8.8:53'",
            "    check_interval: 300s",
            "    check_tolerance: 50ms",
            "}",
        ]
    )


def emit_experimental() -> str:
    return "\n".join(
        [
            "experimental {",
            "    native_api {",
            "        enabled: true",
            "        listen: '0.0.0.0:9527'",
            "        password_auth: true",
            "        allow_anonymous_loopback: false",
            "        config_write: true",
            "        ui: 'embedded'",
            "    }",
            "    cache_file {",
            "        enabled: true",
            "    }",
            "}",
        ]
    )


def emit_subscription_placeholder() -> str:
    return "\n".join(
        [
            "# 在此填入節點或訂閱。請勿把真實訂閱提交到公開倉庫。",
            "# node {",
            "#     placeholder: 'socks5://127.0.0.1:1080'",
            "# }",
            "# subscription {",
            "#     provider: 'https://example.com/subscription' {",
            "#         interval: 6h",
            "#         route: direct",
            "#     }",
            "# }",
        ]
    )


def emit_entry_config(
    label: str,
    style_label: str,
    tmpl: Template,
    upstream_sha: str,
    dns_text: str,
    groups_text: str,
    routing_files: list[str],
) -> str:
    include_lines = ["include {"]
    for name in routing_files:
        include_lines.append(f"    {name}")
    include_lines.append("}")
    return "\n".join(
        [
            f"# honk 路由配置：{label} × {style_label}",
            f"# 來源：Aethersailor/Custom_OpenClash_Rules {tmpl.path.name}",
            f"# 上游提交：{upstream_sha}",
            "# 部署到 /etc/honk/：入口檔 config.dae 加上同目錄 routing-N.dae。",
            "# 每個 .dae 都低於 Honk 網頁面板 61440 bytes 上限，可直接在面板編輯。",
            "",
            "\n".join(include_lines),
            "",
            emit_global(),
            "",
            emit_experimental(),
            "",
            dns_text,
            "",
            groups_text,
            "",
            "routing {",
            "    # 迴圈防護、私網直連與廣告攔截保持在最前",
            *HEADER_ROUTING,
            "}",
            "",
            emit_subscription_placeholder(),
            "",
        ]
    )


def emit_full_config(
    label: str,
    style_label: str,
    tmpl: Template,
    upstream_sha: str,
    dns_text: str,
    groups_text: str,
    remaining_lines: list[str],
    fallback: str,
) -> str:
    return "\n".join(
        [
            f"# honk 單檔路由配置：{label} × {style_label}",
            f"# 來源：Aethersailor/Custom_OpenClash_Rules {tmpl.path.name}",
            f"# 上游提交：{upstream_sha}",
            "# 僅供 SSH 一次寫入 /etc/honk/config.dae。此檔超過 61440 bytes，無法在 Honk 網頁面板編輯。",
            "# 面板部署請改用同變體的 config.dae + routing-N.dae 分割包。",
            "",
            emit_global(),
            "",
            emit_experimental(),
            "",
            dns_text,
            "",
            groups_text,
            "",
            "routing {",
            "    # 迴圈防護、私網直連與廣告攔截保持在最前",
            *HEADER_ROUTING,
            *remaining_lines,
            f"    fallback: {fallback}",
            "}",
            "",
            emit_subscription_placeholder(),
            "",
        ]
    )


def emit_config(
    upstream: Path,
    tmpl: Template,
    style: str,
    upstream_sha: str,
) -> tuple[str, str, list[str], ConvertStats, str]:
    stats = ConvertStats(template=tmpl.name, style=style)
    remaining_lines: list[str] = []
    fallback = "proxy"
    direct_dns: list[ClashRule] = []
    proxy_dns: list[ClashRule] = []
    source_rules = 0

    for ruleset in tmpl.rulesets:
        kind, payload = classify_ruleset(ruleset.payload)
        if kind == "final":
            fallback = resolve_outbound(ruleset.clash_group, style)
            continue
        # Header already emits private geosite/geoip with must.
        if kind in {"geosite", "geoip"} and payload.lower() == "private":
            continue
        if kind == "geosite" and payload.lower() == "category-ads-all":
            continue
        lines, count, rules = convert_ruleset(upstream, ruleset, style)
        remaining_lines.extend(lines)
        source_rules += count
        outbound = resolve_outbound(ruleset.clash_group, style)
        if outbound == "direct":
            direct_dns.extend(rules)
        elif outbound not in REGION_GROUPS:
            proxy_dns.extend(rules)

    groups_text = emit_groups(tmpl, style)
    group_count = groups_text.count("policy:")
    dns_text = emit_dns(collect_dns_qnames(direct_dns), collect_dns_qnames(proxy_dns))
    label = TEMPLATE_LABELS[tmpl.name]
    style_label = "精簡分組" if style == "streamlined" else "完整分組"

    packed = pack_routing_files(split_routing_blocks(remaining_lines), fallback)
    routing_names = [f"routing-{idx}.dae" for idx in range(1, len(packed) + 1)]
    config = emit_entry_config(label, style_label, tmpl, upstream_sha, dns_text, groups_text, routing_names)
    full_config = emit_full_config(
        label, style_label, tmpl, upstream_sha, dns_text, groups_text, remaining_lines, fallback
    )

    stats.routing_rules = (
        len(HEADER_ROUTING)
        + sum(1 for line in remaining_lines if " -> " in line)
        + 1
    )
    stats.source_rules = source_rules
    stats.groups = group_count
    return config, full_config, packed, stats, fallback


def emit_fragment(upstream: Path, filename: str, outbound: str) -> list[tuple[str, str]]:
    rel, kind = FRAGMENT_SOURCES[filename]
    rules = load_source_rules(upstream, rel, kind)
    body, _ = emit_rules_for_clash_rules(rules, outbound)
    comments = [
        f"# 獨立規則片段：{filename}",
        f"# 來源：{rel}",
        "# 注意：honk 會先執行入口檔 routing，再執行 include 檔 routing。",
        "# 分割包的入口檔已包含完整路由；這些片段僅供自行掛載自訂列表。",
        "# 每個片段都低於 Honk 網頁面板 61440 bytes 上限。",
    ]
    packed = pack_routing_files(split_routing_blocks(body), fallback=None, header_comments=comments)
    if len(packed) == 1:
        return [(filename, packed[0])]
    stem = filename[: -len(".dae")]
    return [(f"{stem}-{idx}.dae", text) for idx, text in enumerate(packed, start=1)]


def emit_secrets_example() -> str:
    return "\n".join(
        [
            "# 可選：複製為 secrets.dae 後填入節點或訂閱。",
            "# 入口檔不再 include secrets.dae；若要使用，請自行加入 include。",
            "# 請勿把真實訂閱提交到公開倉庫。",
            "",
            "node {",
            "    placeholder: 'socks5://127.0.0.1:1080'",
            "}",
            "",
            "# subscription {",
            "#     provider: 'https://example.com/subscription' {",
            "#         interval: 6h",
            "#         route: direct",
            "#     }",
            "# }",
            "",
        ]
    )


def selected_templates(value: str) -> list[str]:
    if value == "all":
        return ["standard", "lite", "full"]
    if value not in TEMPLATES:
        die(f"unknown template: {value}")
    return [value]


def selected_styles(value: str) -> list[str]:
    if value == "both":
        return ["streamlined", "full"]
    if value not in GROUP_STYLES:
        die(f"unknown group style: {value}")
    return [value]


def git_sha(upstream: Path) -> str:
    head = upstream / ".git" / "HEAD"
    if not head.exists():
        return "unknown"
    text = head.read_text(encoding="utf-8").strip()
    if text.startswith("ref:"):
        ref = text.split(" ", 1)[1]
        ref_path = upstream / ".git" / ref
        if ref_path.exists():
            return ref_path.read_text(encoding="utf-8").strip()
    return text


def convert(
    upstream: Path,
    output: Path,
    templates: str = "all",
    group_style: str = "both",
) -> dict:
    upstream = upstream.resolve()
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    sha = git_sha(upstream)
    summary = {
        "upstream_sha": sha,
        "variants": [],
        "fragments": [],
    }
    secrets = emit_secrets_example()

    for template_name in selected_templates(templates):
        ini_path = upstream / TEMPLATES[template_name]
        if not ini_path.is_file():
            die(f"missing template: {ini_path}")
        tmpl = parse_template(ini_path, template_name)
        for style in selected_styles(group_style):
            variant = f"{template_name}-{style}"
            variant_dir = output / variant
            if variant_dir.exists():
                for stale in variant_dir.rglob("*"):
                    if stale.is_file():
                        stale.unlink()
            rules_dir = variant_dir / "rules.d"
            rules_dir.mkdir(parents=True, exist_ok=True)
            config, full_config, packed, stats, _fallback = emit_config(upstream, tmpl, style, sha)
            config_path = variant_dir / "config.dae"
            config_path.write_text(config, encoding="utf-8")
            assert_file_budget(config_path, config)
            full_path = variant_dir / "config.full.dae"
            full_path.write_text(full_config, encoding="utf-8")
            routing_files = []
            for idx, text in enumerate(packed, start=1):
                name = f"routing-{idx}.dae"
                path = variant_dir / name
                path.write_text(text, encoding="utf-8")
                assert_file_budget(path, text)
                routing_files.append(f"{variant}/{name}")
            (variant_dir / "secrets.dae.example").write_text(secrets, encoding="utf-8")
            fragment_targets = {
                "custom_direct.dae": "direct",
                "custom_proxy.dae": resolve_outbound("🚀 手动选择", style),
                "steam_cdn.dae": "direct",
                "game_download_cdn.dae": "direct",
                "custom_port_direct.dae": resolve_outbound("🔀 非标端口", style),
            }
            # Lite does not use Steam_CDN; Full uses Steam_CDN; Standard uses Steam_CDN.
            wanted = ["custom_direct.dae", "custom_proxy.dae", "custom_port_direct.dae"]
            if template_name == "lite":
                wanted.append("game_download_cdn.dae")
            else:
                wanted.append("steam_cdn.dae")
            for frag in wanted:
                for frag_name, text in emit_fragment(upstream, frag, fragment_targets[frag]):
                    path = rules_dir / frag_name
                    path.write_text(text, encoding="utf-8")
                    assert_file_budget(path, text)
                    summary["fragments"].append(f"{variant}/rules.d/{frag_name}")
            summary["variants"].append(
                {
                    "name": variant,
                    "template": template_name,
                    "style": style,
                    "routing_rules": stats.routing_rules,
                    "source_rules": stats.source_rules,
                    "groups": stats.groups,
                    "config": f"{variant}/config.dae",
                    "full_config": f"{variant}/config.full.dae",
                    "routing_files": routing_files,
                    "config_bytes": utf8_len(config),
                    "full_config_bytes": utf8_len(full_config),
                }
            )

    (output / "conversion-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", required=True, type=Path, help="Path to Custom_OpenClash_Rules checkout")
    parser.add_argument("--output", required=True, type=Path, help="Output directory")
    parser.add_argument("--templates", default="all", choices=["all", "standard", "lite", "full"])
    parser.add_argument("--group-style", default="both", choices=["both", "streamlined", "full"])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = convert(args.upstream, args.output, args.templates, args.group_style)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
