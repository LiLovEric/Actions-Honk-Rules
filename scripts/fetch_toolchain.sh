#!/usr/bin/env bash
# Download pinned honk-core v0.1.0-beta.8 Linux x86_64 binary and MetaCubeX geodata.
set -euo pipefail

DEST="${1:-.toolchain}"
HONK_TAG="${HONK_TAG:-v0.1.0-beta.8}"
mkdir -p "$DEST/honk" "$DEST/geodata"

python3 - "$DEST" "$HONK_TAG" <<'PY'
import json, os, sys, urllib.request

dest = sys.argv[1]
tag = sys.argv[2]
headers = {"Accept": "application/vnd.github+json", "User-Agent": "Actions-Honk-Rules"}
token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
if token:
    headers["Authorization"] = f"Bearer {token}"
req = urllib.request.Request(
    f"https://api.github.com/repos/daeuniverse/honk/releases/tags/{tag}",
    headers=headers,
)
with urllib.request.urlopen(req) as resp:
    rel = json.load(resp)

names = {a["name"]: a for a in rel.get("assets") or []}
asset = None
for candidate in (
    f"honk-core-{tag}-x86_64-unknown-linux-musl-full.tar.gz",
    f"honk-core-{tag}-x86_64-unknown-linux-musl-stock-full.tar.gz",
    f"honk-core-{tag}-x86_64-unknown-linux-gnu-full.tar.gz",
):
    if candidate in names:
        asset = names[candidate]
        break

if not asset:
    raise SystemExit(f"no suitable honk x86_64 release asset found for {tag}")

print(f"honk release: {tag} asset: {asset['name']}")
urllib.request.urlretrieve(asset["browser_download_url"], os.path.join(dest, "honk", "honk.tgz"))
open(os.path.join(dest, "honk", "VERSION"), "w", encoding="utf-8").write(tag + "\n")
PY

tar -xzf "$DEST/honk/honk.tgz" -C "$DEST/honk"
HONK_BIN="$(find "$DEST/honk" -type f -name honk-core | head -n 1)"
if [[ -z "$HONK_BIN" ]]; then
  echo "honk-core binary missing after extract" >&2
  exit 1
fi
chmod +x "$HONK_BIN"
ln -sfn "$(realpath "$HONK_BIN")" "$DEST/honk/honk-core"
"$DEST/honk/honk-core" --version

curl -fsSL -o "$DEST/geodata/geosite.dat" \
  "https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geosite.dat"
curl -fsSL -o "$DEST/geodata/geoip.dat" \
  "https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.dat"
ls -lh "$DEST/geodata/geosite.dat" "$DEST/geodata/geoip.dat"
