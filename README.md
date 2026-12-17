# PUBG MORTAR FCS · 绝地求生迫击炮战术火控终端

[![在线访问](https://img.shields.io/badge/在线访问-pubg.ovov.co-38e59d?style=flat-square)](https://pubg.ovov.co)
[![公会](https://img.shields.io/badge/公会-Dragon__Fury-ffb020?style=flat-square)](#公会信息)
[![QQ群](https://img.shields.io/badge/QQ群-323655570-12b7f5?style=flat-square)](#公会信息)
[![前端](https://img.shields.io/badge/Leaflet-1.9.4-199900?style=flat-square)](https://leafletjs.com/)
[![构建](https://img.shields.io/badge/Build-GitHub%20Actions-2088ff?style=flat-square)](../../actions)

面向 **PUBG 绝地求生** 玩家的纯网页迫击炮测距与弹道辅助工具。基于 **Leaflet `CRS.Simple` + 超清 WebP 瓦片金字塔** 构建，支持无缩放模糊的多级底图加载、高低差密位修正、实时地形剖面预览、语音播报、弹着倒计时与 URL 协同分享。

- **在线地址**：[https://pubg.ovov.co](https://pubg.ovov.co)
- **所属公会**：`Dragon_Fury`（公会 QQ 群：`323655570`）

---

## 核心功能

- **超清瓦片地图**：前端通过 `manifest.json` 自动载入多级 `512px` WebP 瓦片金字塔，放大可看清房区与道路网格；支持鼠标悬停实时读取米制坐标。
- **拖拽式标点与射程环**：支持「自动轮换 / 设炮位 (M) / 设目标 (T)」三种标点模式，标记点可直接拖拽微调；自动绘制 `121 m` 最小盲区红圈、`200–600 m` 辅助等距环与 `700 m` 最大射程绿圈。
- **高抛弹道求解**：按无空气阻力高抛近似方程（`R_MAX = 700 m`、`MIN_RANGE = 121 m`、`g = 9.8 m/s²`）实时计算：
  - 建议密位（高抛）
  - 水平距离（m）
  - 精确方位角（0–360°）
  - 预计飞行时间（s）与弹道最高点
- **高低差修正与剖面可视化**：
  - 默认提供 `-300 m ~ +300 m` 手动高低差微调（正值为低打高，负值为高打低）。
  - 接入可选的二进制高度图（`height.bin`）后，自动切换为真实海拔读数，并在地图与剖面图中对可能撞山的山脊标注 `✕` 遮挡预警。
- **实战辅助与协同**：
  - **发射倒计时**：基于 Web Audio API 的发射提示音、最后 3 秒倒计时滴声与弹着提示。
  - **语音播报**：调用浏览器 Web Speech API（中文）播报方位角、密位与飞行时间。
  - **一键分享**：生成带 `?map=...&m=x,y&t=x,y&dh=...` 参数的坐标链接，队友打开即可同步标点。
- **公会名片**：右侧面板内置 `Dragon_Fury` 公会信息卡片，支持一键复制 QQ 群号。

---

## 支持地图清单

工作流会自动检索 `pubg/api-assets` 的 `Assets/Maps` 目录并批量切图（实际成功上线的地图列表以最新一次 Actions 日志中的「构建汇总」为准）：

| 地图 ID | 显示名称 | 设定边长 | 常见匹配前缀 |
| :--- | :--- | :--- | :--- |
| `erangel` | 艾伦格 Erangel | 8×8 km | `erangel`, `baltic` |
| `miramar` | 米拉玛 Miramar | 8×8 km | `miramar`, `desert` |
| `taego` | 泰戈 Taego | 8×8 km | `taego`, `tiger` |
| `rondo` | 荣都 Rondo | 8×8 km | `rondo`, `neon` |
| `deston` | 帝斯顿 Deston | 8×8 km | `deston`, `kiki` |
| `vikendi` | 维寒迪 Vikendi | 8×8 km | `vikendi`, `dihorotok` |
| `sanhok` | 萨诺 Sanhok | 4×4 km | `sanhok`, `savage` |
| `paramo` | 帕拉莫 Paramo | 3×3 km | `paramo`, `chimera` |
| `karakin` | 卡拉金 Karakin | 2×2 km | `karakin`, `summerland` |
| `haven` | 褐湾 Haven | 1×1 km | `haven`, `heaven` |

> **比例尺提示**：上游 `pubg/api-assets` 仓库并非实时随每个游戏补丁更新（曾停留在 2024 年 10 月的 31.2 版本左右），部分后续翻新地形或尺寸变更的地图可能存在差异，建议在实战前用 `700 m` 绿圈对照游戏内 `100 m` 小白格抽查核对。

---

## 仓库目录结构

仓库仅需维护 3 个核心源文件，无需把几十 MB 的原图或数千张瓦片提交进 Git：

```text
.
├── index.html                    # 前端单页应用（Leaflet 瓦片加载与火控面板）
├── tools/
│   └── tile_gen.py               # Python 切图脚本（生成 WebP/JPG 瓦片与可选 height.bin）
├── .github/
│   └── workflows/
│       └── deploy.yml            # GitHub Actions 自动拉图、切图并部署至 Pages
└── README.md
```

构建时会自动生成以下产物目录并仅将 `dist/` 发布到 GitHub Pages：

```text
dist/
├── index.html
├── .nojekyll
└── maps/
    ├── manifest.json             # 地图清单（前端启动时读取）
    └── <map_id>/
        ├── tiles/{z}/{x}/{y}.webp
        └── height.bin            # 可选：512×512 小端 uint16 海拔网格
```

---

## 部署说明（GitHub Actions + Pages）

本项目**不需要**在运行期启动 Python 后端。`tools/tile_gen.py` 仅在 GitHub Actions 构建阶段运行一次，最终上线的是纯静态网页。

1. 准备包含上述 3 个核心文件的仓库（推荐公开仓库以获得更宽松的 Pages 与 Actions 额度）。
2. 打开仓库 **Settings → Pages**，在 **Build and deployment → Source** 中选择 **`GitHub Actions`**。
3. 进入顶部 **Actions** 标签页，运行 **`Build Tiles and Deploy to Pages`** 工作流（全量拉取与切图通常需要约 3–8 分钟）。
4. （可选）绑定自定义子域名：在 DNS 服务商添加 `CNAME` 记录（例如 `pubg` 指向 `<你的用户名>.github.io`），然后在仓库 **Settings → Pages → Custom domain** 填入域名，待 DNS 检查通过后勾选 **Enforce HTTPS**。

---

## 本地调试与手动切图

如果需要自行替换最新原图或接入 16-bit 灰度高度图，可在本地运行切图脚本：

```bash
# 1. 安装依赖（需 Python 3.9+）
pip install pillow

# 2. 生成瓦片金字塔（以艾伦格为例）
python tools/tile_gen.py \
  --id erangel \
  --name "艾伦格 Erangel" \
  --input raw_maps/Erangel_Main_High_Res.png \
  --size 8000 \
  --out maps \
  --quality 75 \
  --version-note "api-assets"

# 可选：同时转换 16-bit / 8-bit 灰度高度图，开启自动海拔与山体遮挡预警
# 追加参数：--heightmap raw_maps/erangel_height16.png --elev-grid 512 --min-elev 0 --max-elev 300

# 3. 启动本地静态服务预览（请勿直接双击打开 index.html）
python -m http.server 8080
# 浏览器访问 http://localhost:8080
```

### `tile_gen.py` 常用参数

| 参数 | 必填 | 默认值 | 说明 |
| :--- | :---: | :--- | :--- |
| `--id` | 是 | - | 地图英文 ID（如 `erangel`） |
| `--name` | 是 | - | 前端下拉菜单显示名 |
| `--input` | 是 | - | 原始底图 PNG/JPG 路径 |
| `--size` | 是 | - | 地图真实边长（米），如 `8000` / `4000` / `2000` |
| `--out` | 否 | `maps` | 输出根目录 |
| `--tile-size` | 否 | `512` | 单张瓦片像素尺寸 |
| `--format` | 否 | `webp` | 输出格式（`webp` 或 `jpg`） |
| `--quality` | 否 | `82` | 图像压缩质量（`1–100`）；`deploy.yml` 中默认使用 `75` |
| `--version-note` | 否 | 空 | 显示在前端的底图版本备注 |
| `--heightmap` | 否 | 空 | 灰度高度图路径（支持 16-bit / 8-bit PNG） |
| `--elev-grid` | 否 | `512` | `height.bin` 采样网格边长 |
| `--min-elev` / `--max-elev` | 否 | `0` / `300` | 灰度最小值/最大值对应的海拔（米） |

---

## 常见自定义配置

- **修改公会信息**：编辑 `index.html` 中的 `CLAN_INFO` 常量及 `.clan-card` 区域的展示文案（同时可同步修改 `<title>` 与 `<meta description>`）。
- **调整迫击炮物理参数**：若后续游戏补丁调整射程或盲区，修改 `index.html` 顶部的 `PHYSICS` 常量（`R_MAX`、`MIN_RANGE`、`G`）。
- **增减构建地图**：在 `.github/workflows/deploy.yml` 的 `MAPS` 列表中注释或新增对应条目即可。
- **迁移瓦片至对象存储 / CDN**：将 `dist/maps/` 上传至 Cloudflare R2、腾讯云 COS 或阿里云 OSS（需配置 CORS 允许前端域名 `GET`/`HEAD`），再修改 `index.html` 顶部 `CONFIG.tileBaseUrl`。
- **国内访问优化**：`index.html` 默认从 `unpkg.com` 引入 Leaflet 1.9.4；若部分网络访问缓慢，可将 `leaflet.css` 与 `leaflet.js` 下载至 `vendor/leaflet/` 并改为相对路径引用，同时在 `deploy.yml` 的 `Prepare static site` 步骤中加入 `cp -r vendor dist/vendor`。

---

## 公会信息

- **公会名称**：`Dragon_Fury`
- **公会 QQ 群**：`323655570`

欢迎各位 PUBG 玩家加入交流迫击炮点位、日常开黑与战术配合。

---

## 数据来源与免责声明

- **地图底图来源**：构建脚本自动从社区公开仓库 [`pubg/api-assets`](https://github.com/pubg/api-assets) 拉取地图资源，其优先通过 Git LFS 媒体地址下载，并在失败时回退至 raw 地址。
- **弹道模型说明**：页面计算的密位与飞行时间基于经典无空气阻力高抛抛物线近似，实际游戏内落点可能受模型差异、目标楼层高度、墙体遮挡或版本改动影响，结果仅供参考。
- **合规与版权声明**：本项目为非官方开源爱好者工具，与 KRAFTON、PUBG Corporation 无隶属或合作关系。所有计算均在浏览器本地完成，不读取游戏内存、不注入游戏进程、不在游戏画面上叠加覆层。
