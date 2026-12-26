#!/usr/bin/env bash
# Download the latest daeuniverse/honk Linux x86_64 binary and MetaCubeX geodata.
set -euo pipefail

DEST="${1:-.toolchain}"
mkdir -p "$DEST/honk" "$DEST/geodata"

python3 - "$DEST" <<'PY'
import json, os, sys, urllib.request

dest = sys.argv[1]
headers = {"Accept": "application/vnd.github+json", "User-Agent": "Actions-Honk-Rules"}
token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
if token:
    headers["Authorization"] = f"Bearer {token}"
req = urllib.request.Request(
    "https://api.github.com/repos/daeuniverse/honk/releases?per_page=20",
    headers=headers,
)
with urllib.request.urlopen(req) as resp:
    releases = json.load(resp)

asset = None
tag = None
for rel in releases:
    if rel.get("draft"):
        continue
    names = {a["name"]: a for a in rel.get("assets") or []}
    # Prefer musl full, then musl stock-full, then gnu full.
    for candidate in (
        f"honk-core-{rel['tag_name']}-x86_64-unknown-linux-musl-full.tar.gz",
        f"honk-core-{rel['tag_name']}-x86_64-unknown-linux-musl-stock-full.tar.gz",
        f"honk-core-{rel['tag_name']}-x86_64-unknown-linux-gnu-full.tar.gz",
    ):
        if candidate in names:
            asset = names[candidate]
            tag = rel["tag_name"]
            break
    if asset:
        break

if not asset:
    raise SystemExit("no suitable honk x86_64 release asset found")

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
