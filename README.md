# Actions-Honk-Rules

把 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) 轉成 [honk](https://github.com/daeuniverse/honk)（dae 方言）路由配置，並用真實 `honk-core` 校驗後發布到 GitHub Releases。

## 執行同步

1. 打開本倉庫的 **Actions** → **Sync Honk Rules** → **Run workflow**。
2. 可選參數：
   - `templates`：`all` / `standard` / `lite` / `full`
   - `group_style`：`both` / `streamlined` / `full`
   - `upstream_ref`：上游分支或 tag，預設 `main`
   - `publish_release`：是否建立 `rules-YYYY.MM.DD-HHMM` Release
3. 工作流程會抓取上游模板與規則、轉換、用最新 honk x86_64 二進位 + `geosite.dat` / `geoip.dat` 啟動 `--mock-ebpf` 校驗，通過後上傳 Artifacts；`publish_release=true` 時再建立 Release。

本機轉換：

```bash
git clone --depth 1 https://github.com/Aethersailor/Custom_OpenClash_Rules.git upstream
python3 scripts/convert_rules.py --upstream upstream --output dist --templates all --group-style both
bash scripts/fetch_toolchain.sh .toolchain
python3 scripts/validate_honk.py --honk .toolchain/honk/honk-core --output dist --geodata .toolchain/geodata
```

## Release 內容

每個變體是「模板 × 分組風格」：

| 檔名 | 說明 |
| --- | --- |
| `standard-streamlined` | 標準版 × 精簡分組（`proxy` / `ai` / `media` / `gaming` + 地區組） |
| `standard-full` | 標準版 × 完整分組（保留模板內各業務組） |
| `lite-streamlined` | 輕量版 × 精簡分組 |
| `lite-full` | 輕量版 × 完整分組 |
| `full-streamlined` | 重度分流版 × 精簡分組 |
| `full-full` | 重度分流版 × 完整分組 |

Release 資產：

- `*-config.dae`：可直接放到 `/etc/honk/config.dae` 的入口配置
- `*.tar.gz`：該變體完整目錄，含 `config.dae`、`secrets.dae.example`、`rules.d/*.dae`
- `honk-rules-all.tar.gz`：本次產出的全部變體
- `SHA256SUMS.txt`：校驗和

`rules.d/` 是獨立自訂規則片段（`custom_direct`、`custom_proxy`、`steam_cdn` 或 `game_download_cdn`、`custom_port_direct`）。honk 會**先執行入口檔 `routing {}`，再執行 include 檔的 `routing {}`**。若要維持上游由上而下的優先順序，請直接使用完整 `config.dae`；只有在你自己的入口檔尚未寫路由、且只想掛自訂列表時，才 include `rules.d/`。

## 部署到 OpenWrt / OpenONU

1. 安裝 honk 與 `luci-app-honk`，確認設定目錄為 `/etc/honk/`。
2. 下載對應變體，把 `config.dae` 放到 `/etc/honk/config.dae`。
3. 複製 `secrets.dae.example` 為 `/etc/honk/secrets.dae`，填入節點或訂閱。入口檔已包含：

```dae
include {
    secrets.dae
}
```

4. 按需修改 `global.lan_interface`（預設 `br-lan`）、`wan_interface: auto`。
5. 下載 Geo 資料到 honk 會搜尋的目錄，例如 `/etc/honk/data/` 或 `/usr/share/honk/`：

```bash
mkdir -p /etc/honk/data
curl -L -o /etc/honk/data/geosite.dat \
  https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geosite.dat
curl -L -o /etc/honk/data/geoip.dat \
  https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.dat
```

6. 重啟 honk / 在 LuCI 套用配置。產生檔預設：
   - `lan_interface: 'br-lan'`
   - `bootstrap_resolver: '223.5.5.5:53'`
   - `store_subscribe: true`
   - DNS 使用 Tier 2：`cache {}`、`upstream {}`、扁平 `routing { qname(...) -> ... fallback: ... }`

地區組過濾使用 Rust regex 可接受的寫法，不含 PCRE 前瞻／後顧。`DOMAIN-SUFFIX,example.com` 會轉成 `full: example.com, suffix: .example.com`，避免 `suffix:` 的裸字尾誤匹配 `notexample.com`。
