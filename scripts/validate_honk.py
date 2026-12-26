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
)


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


def run_honk(honk: Path, config: Path, workdir: Path, timeout: float = 20.0) -> str:
    honk = honk.expanduser().resolve()
    config = config.expanduser().resolve()
    workdir = workdir.expanduser().resolve()
    env = os.environ.copy()
    env["DAE_LOCATION_ASSET"] = str(workdir)
    env["RUST_LOG"] = "info"
    proc = subprocess.Popen(
        [
            str(honk),
            "--config",
            str(config),
            "--mock-ebpf",
            "--disable-timestamp",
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
        return text
    finally:
        if proc.poll() is None:
            proc.kill()


def prepare_entry(config: Path, workdir: Path) -> Path:
    dest = workdir / "config.dae"
    shutil.copy2(config, dest)
    secrets_example = config.parent / "secrets.dae.example"
    secrets = workdir / "secrets.dae"
    if secrets_example.is_file():
        shutil.copy2(secrets_example, secrets)
    elif not secrets.exists():
        secrets.write_text(
            "node {\n    placeholder: 'socks5://127.0.0.1:1080'\n}\n",
            encoding="utf-8",
        )
    # mock-ebpf warns when NFQUEUE is requested; keep production defaults in
    # published configs and only relax the copied validation file.
    text = dest.read_text(encoding="utf-8")
    text = text.replace("nfqueue_enable: true", "nfqueue_enable: false")
    text = text.replace("data_dir: '/etc/honk/data'", f"data_dir: '{workdir / 'data'}'")
    dest.write_text(text, encoding="utf-8")
    (workdir / "data").mkdir(exist_ok=True)
    return dest


def wrap_fragment(fragment: Path, workdir: Path) -> Path:
    dest = workdir / "config.dae"
    dest.write_text(
        "\n".join(
            [
                "include {",
                "    secrets.dae",
                f"    {fragment.name}",
                "}",
                "",
                "global {",
                "    wan_interface: auto",
                "    nfqueue_enable: false",
                f"    data_dir: '{workdir / 'data'}'",
                "}",
                "",
                "group {",
                "    proxy {",
                "        filter: name('placeholder')",
                "        policy: selector",
                "    }",
                "    final {",
                "        filter: group(proxy)",
                "        policy: selector",
                "    }",
                "    nonstandard {",
                "        filter: group(proxy)",
                "        policy: selector",
                "    }",
                "}",
                "",
                "routing {",
                "    fallback: proxy",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    shutil.copy2(fragment, workdir / fragment.name)
    (workdir / "secrets.dae").write_text(
        "node {\n    placeholder: 'socks5://127.0.0.1:1080'\n}\n",
        encoding="utf-8",
    )
    (workdir / "data").mkdir(exist_ok=True)
    return dest


def validate_tree(honk: Path, output: Path, geodata: Path) -> None:
    configs = sorted(output.glob("*/config.dae"))
    fragments = sorted(output.glob("*/rules.d/*.dae"))
    if not configs:
        die(f"no config.dae files under {output}")
    for config in configs:
        with tempfile.TemporaryDirectory(prefix="honk-validate-") as tmp:
            workdir = Path(tmp)
            copy_geodata(geodata, workdir)
            entry = prepare_entry(config, workdir)
            print(f"validate {config}")
            run_honk(honk, entry, workdir)
    for fragment in fragments:
        with tempfile.TemporaryDirectory(prefix="honk-frag-") as tmp:
            workdir = Path(tmp)
            copy_geodata(geodata, workdir)
            entry = wrap_fragment(fragment, workdir)
            print(f"validate {fragment}")
            run_honk(honk, entry, workdir)
    print(f"validated {len(configs)} configs and {len(fragments)} fragments")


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
