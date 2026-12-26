#!/usr/bin/env python3
"""Validate generated honk configs with the real honk-core binary."""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WEB_UI_MAX_BYTES = 61_440
GUARD_FILE_BYTES = 55_000

FAIL_MARKERS = (
    "fatal error",
    "Error:",
    "could not parse this filter",
    "Invalid regex",
    "empty_geosite",
    "empty_geoip",
    "routing target is not a declared group",
    "legacy-include-opener",
    "mixed-dns-routing",
    "mixed-dns-cache",
    "honk_config::diagnostic",
    "legacy-config-warning",
    "unknown-key",
    "udp_check_dns",
)

SKIP_SIZE_NAMES = {"config.full.dae"}


def die(message: str) -> None:
    raise SystemExit(message)


def resolve_cli_paths(honk: Path, output: Path, geodata: Path) -> tuple[Path, Path, Path]:
    """Resolve CLI paths before honk is launched with cwd set to a temp workdir."""
    return honk.expanduser().resolve(), output.expanduser().resolve(), geodata.expanduser().resolve()


def copy_geodata(asset_dir: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("geosite.dat", "geoip.dat"):
        src = asset_dir / name
        if not src.is_file():
            die(f"missing geodata: {src}")
        shutil.copy2(src, dest / name)


def file_size(path: Path) -> int:
    # Honk's web UI limit is measured in UTF-8 bytes, not Unicode characters.
    return len(path.read_bytes())


def assert_split_file_sizes(variant_dir: Path) -> None:
    dae_files = sorted(variant_dir.rglob("*.dae"))
    if not dae_files:
        die(f"no .dae files under {variant_dir}")
    for path in dae_files:
        if path.name in SKIP_SIZE_NAMES:
            continue
        size = file_size(path)
        if size >= WEB_UI_MAX_BYTES:
            die(f"{path} is {size} bytes; Honk web UI limit is {WEB_UI_MAX_BYTES}")
        if size > GUARD_FILE_BYTES:
            die(f"{path} is {size} bytes; exceeds recommended guard {GUARD_FILE_BYTES}")


def run_honk(honk: Path, config: Path, workdir: Path, timeout: float = 20.0) -> str:
    honk = honk.expanduser().resolve()
    config = config.expanduser().resolve()
    workdir = workdir.expanduser().resolve()
    env = os.environ.copy()
    env["DAE_LOCATION_ASSET"] = str(workdir)
    # Published configs use log_level: error; raise the filter so startup is visible.
    env["RUST_LOG"] = "info"
    data_dir = workdir / "data"
    proc = subprocess.Popen(
        [
            str(honk),
            "--config",
            str(config),
            "--mock-ebpf",
            "--disable-timestamp",
            "--data-dir",
            str(data_dir),
        ],
        cwd=str(workdir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    output: list[str] = []
    deadline = time.time() + timeout
    running = False
    try:
        assert proc.stdout is not None
        while time.time() < deadline:
            line = proc.stdout.readline()
            if line:
                output.append(line)
                if "honk-core is running." in line:
                    running = True
                    break
                if proc.poll() is not None:
                    rest = proc.stdout.read()
                    if rest:
                        output.append(rest)
                    break
            elif proc.poll() is not None:
                break
            else:
                time.sleep(0.05)
        text = "".join(output)
        if not running:
            proc.send_signal(signal.SIGTERM)
            try:
                extra, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                extra, _ = proc.communicate(timeout=5)
            if extra:
                text += extra
            die(f"honk failed to start for {config}:\n{text}")
        for marker in FAIL_MARKERS:
            if marker in text:
                proc.send_signal(signal.SIGTERM)
                proc.communicate(timeout=5)
                die(f"honk reported {marker!r} for {config}:\n{text}")
        proc.send_signal(signal.SIGTERM)
        try:
            extra, _ = proc.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            extra, _ = proc.communicate(timeout=5)
        if extra:
            text += extra
        for marker in FAIL_MARKERS:
            if marker in text:
                die(f"honk reported {marker!r} for {config}:\n{text}")
        return text
    finally:
        if proc.poll() is None:
            proc.kill()


def relax_validation_config(text: str, workdir: Path) -> str:
    # mock-ebpf warns when NFQUEUE is requested; keep production defaults in
    # published configs and only relax the copied validation file.
    text = text.replace("nfqueue_enable: true", "nfqueue_enable: false")
    text = text.replace("data_dir: '/etc/honk/data'", f"data_dir: '{workdir / 'data'}'")
    if "placeholder:" not in text:
        text += "\nnode {\n    placeholder: 'socks5://127.0.0.1:1080'\n}\n"
    return text


def prepare_bundle(config: Path, workdir: Path) -> Path:
    variant_dir = config.parent
    for src in variant_dir.rglob("*"):
        if src.is_file():
            dest = workdir / src.relative_to(variant_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    entry = workdir / "config.dae"
    entry.write_text(relax_validation_config(entry.read_text(encoding="utf-8"), workdir), encoding="utf-8")
    (workdir / "data").mkdir(exist_ok=True)
    return entry


def wrap_fragment(fragment: Path, workdir: Path) -> Path:
    dest = workdir / "config.dae"
    dest.write_text(
        "\n".join(
            [
                "include {",
                f"    {fragment.name}",
                "}",
                "",
                "global {",
                "    wan_interface: auto",
                "    nfqueue_enable: false",
                f"    data_dir: '{workdir / 'data'}'",
                "    log_file: ''",
                "}",
                "",
                "node {",
                "    placeholder: 'socks5://127.0.0.1:1080'",
                "}",
                "",
                "group {",
                "    手动选择 {",
                "        filter: name('placeholder')",
                "        policy: selector",
                "    }",
                "    漏网之鱼 {",
                "        filter: group(手动选择)",
                "        policy: selector",
                "    }",
                "    非标端口 {",
                "        filter: group(手动选择)",
                "        policy: selector",
                "    }",
                "}",
                "",
                "routing {",
                "    fallback: 手动选择",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    shutil.copy2(fragment, workdir / fragment.name)
    (workdir / "data").mkdir(exist_ok=True)
    return dest


def validate_tree(honk: Path, output: Path, geodata: Path) -> None:
    configs = sorted(output.glob("*/config.dae"))
    fragments = sorted(output.glob("*/rules.d/*.dae"))
    if not configs:
        die(f"no config.dae files under {output}")
    for config in configs:
        variant_dir = config.parent
        routing_files = sorted(variant_dir.glob("routing-*.dae"))
        if not routing_files:
            die(f"missing split routing files next to {config}")
        include_text = config.read_text(encoding="utf-8")
        for routing in routing_files:
            if routing.name not in include_text:
                die(f"{config} does not include {routing.name}")
        last = routing_files[-1].read_text(encoding="utf-8")
        if "fallback:" not in last:
            die(f"{routing_files[-1]} is missing fallback")
        assert_split_file_sizes(variant_dir)
        with tempfile.TemporaryDirectory(prefix="honk-validate-") as tmp:
            workdir = Path(tmp)
            copy_geodata(geodata, workdir)
            entry = prepare_bundle(config, workdir)
            print(f"validate {config}")
            run_honk(honk, entry, workdir)
        full_config = variant_dir / "config.full.dae"
        if full_config.is_file():
            with tempfile.TemporaryDirectory(prefix="honk-full-") as tmp:
                workdir = Path(tmp)
                copy_geodata(geodata, workdir)
                dest = workdir / "config.dae"
                dest.write_text(
                    relax_validation_config(full_config.read_text(encoding="utf-8"), workdir),
                    encoding="utf-8",
                )
                (workdir / "data").mkdir(exist_ok=True)
                print(f"validate {full_config}")
                run_honk(honk, dest, workdir)
    for fragment in fragments:
        size = file_size(fragment)
        if size >= WEB_UI_MAX_BYTES:
            die(f"{fragment} is {size} bytes; Honk web UI limit is {WEB_UI_MAX_BYTES}")
        with tempfile.TemporaryDirectory(prefix="honk-frag-") as tmp:
            workdir = Path(tmp)
            copy_geodata(geodata, workdir)
            entry = wrap_fragment(fragment, workdir)
            print(f"validate {fragment}")
            run_honk(honk, entry, workdir)
    print(f"validated {len(configs)} split configs and {len(fragments)} fragments")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--honk", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--geodata", required=True, type=Path)
    args = parser.parse_args(argv)
    honk, output, geodata = resolve_cli_paths(args.honk, args.output, args.geodata)
    if not honk.is_file():
        die(f"honk binary not found: {honk}")
    if not output.is_dir():
        die(f"output directory not found: {output}")
    if not geodata.is_dir():
        die(f"geodata directory not found: {geodata}")
    validate_tree(honk, output, geodata)
    return 0


if __name__ == "__main__":
    sys.exit(main())
