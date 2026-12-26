# Actions-Honk-Rules

把 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) 轉成 [honk](https://github.com/daeuniverse/honk)（dae 方言）路由配置，並用真實 `honk-core v0.1.0-beta.8` 校驗後發布到 GitHub Releases。

## 執行同步

1. 打開本倉庫的 **Actions** → **Sync Honk Rules** → **Run workflow**。
2. 可選參數：
   - `templates`：`all` / `standard` / `lite` / `full`
   - `group_style`：`both` / `streamlined` / `full`
   - `upstream_ref`：上游分支或 tag，預設 `main`
   - `publish_release`：是否建立 `rules-YYYY.MM.DD-HHMM` Release
3. 工作流程會抓取上游模板與規則、轉換、用 `honk-core v0.1.0-beta.8` + `geosite.dat` / `geoip.dat` 啟動 `--mock-ebpf` 校驗，通過後上傳 Artifacts；`publish_release=true` 時再建立 Release。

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
| `standard-streamlined` | 標準版 × 精簡分組（`手动选择` / `人工智能` / `国外媒体` / `游戏平台` + 地區組） |
| `standard-full` | 標準版 × 完整分組（保留模板內各業務組，組名為去掉表情與空格後的簡體中文或品牌名） |
| `lite-streamlined` | 輕量版 × 精簡分組 |
| `lite-full` | 輕量版 × 完整分組 |
| `full-streamlined` | 重度分流版 × 精簡分組 |
| `full-full` | 重度分流版 × 完整分組 |

Release 資產：

- `*.tar.gz`：**建議部署方式**。每個變體的分割目錄，含 `config.dae`、`routing-1.dae`…、`config.full.dae`（SSH 單檔）、`secrets.dae.example`、`rules.d/*.dae`
- `honk-rules-all.tar.gz`：本次產出的全部變體
- `*-config.dae`：單檔完整配置，**僅供 SSH 一次寫入**。檔案超過 Honk 網頁面板 / native API 的 **61,440 bytes** 上限，無法在面板編輯
- `SHA256SUMS.txt`：校驗和

Honk 會**先執行入口檔 `routing {}`，再依 include 順序執行 `routing-N.dae`**。最後一個 routing 檔以 `fallback:` 結尾。`rules.d/` 是可選自訂片段；入口檔已包含完整路由，一般不必再 include。若單一片段超過上限，會自動拆成 `custom_direct-1.dae` 這類檔名。

## 部署到 OpenWrt / OpenONU

1. 安裝 honk 與 `luci-app-honk`，確認設定目錄為 `/etc/honk/`。
2. 下載對應變體的 `*.tar.gz`，把目錄內所有 `.dae` 放到 `/etc/honk/`（至少要有 `config.dae` 與全部 `routing-N.dae`）。
3. 在 `config.dae` 底部取消註解並填入 `node` 或 `subscription`。入口檔**不再** `include { secrets.dae }`。
4. 按需修改 `global.lan_interface`（預設 `br-lan`）、`wan_interface: auto`。
5. 下載 Geo 資料到 `/etc/honk/data/`：

```bash
mkdir -p /etc/honk/data
curl -L -o /etc/honk/data/geosite.dat \
  https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geosite.dat
curl -L -o /etc/honk/data/geoip.dat \
  https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.dat
```

6. 重啟 honk。網頁面板在 `http://<路由器 LAN IP>:9527/`。每個分割檔都小於 61,440 bytes（產生時目標 ≤ 45,000），可直接在面板修改。

產生檔預設對齊 OpenONU / honk-core v0.1.0-beta.8：

- `log_level: error`、`log_file: ''`（procd 轉到 `logread`）
- `udp_check_dns: '8.8.8.8:53'`、`check_interval: 300s`
- `experimental.native_api` 使用內建 UI，不含 `clash_api`
- 代理組名稱對齊上游模板：去掉表情、空格與 Honk 不安全標點後的簡體中文或品牌名，例如 `手动选择`、`自动选择`、`香港节点`、`ChatGPT`、`YouTube`、`漏网之鱼`。內建出站仍使用 `direct` / `block`
- 組名不加引號，也不含空格；`routing`、`filter: group(...)`、`fallback:` 與 `default:` 都引用同一套未加引號的組名
- 自動組（`自动选择` 與各地區組）使用 `policy: score`，並設 `interrupt_connections: true`
- 手動 `selector` 組同樣 `interrupt_connections: true`，切換後會斷開舊連線
- DNS：`client_subnet: auto`、本機 `local` 上游；`geosite:private` 走 local，廣告域名 reject
- 路由開頭：組播 / dnsmasq / 私網直連，以及 `geosite:category-ads-all` 攔截

地區組過濾使用 Rust regex 可接受的寫法，不含 PCRE 前瞻／後顧。`DOMAIN-SUFFIX,example.com` 會轉成 `full: example.com, suffix: .example.com`，避免 `suffix:` 的裸字尾誤匹配 `notexample.com`。
