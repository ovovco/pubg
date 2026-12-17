#!/usr/bin/env python3
""" PUBG 官方 API 遥测高度图自动采集与拟合脚本 从官方 /samples -> /matches -> telemetry 采集玩家地面步行三维坐标 (x, y, z)， 使用分位数去楼顶 + 距离变换初始化 + 拉普拉斯平滑填补空洞，生成前端可直接读取的 height.bin。 依赖: pip install numpy scipy 环境变量: PUBG_API_KEY (在 developer.pubg.com 免费申请) """
import argparse
import gzip
import json
import os
import random
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter

API_BASE = "https://api.pubg.com/shards"

# 官方 telemetry mapName -> (站点 map_id, 地图 X/Y 最大厘米范围)
# 参考 PUBG 官方 Telemetry Objects 文档:
# 8x8=816000cm, 4x4=408000cm, 3x3=306000cm, 2x2=204000cm, 1x1=102000cm
MAP_INFO = {
    "Baltic_Main":     ("erangel", 816000.0),
    "Erangel_Main":    ("erangel", 816000.0),
    "Desert_Main":     ("miramar", 816000.0),
    "Tiger_Main":      ("taego",   816000.0),
    "Neon_Main":       ("rondo",   816000.0),
    "Kiki_Main":       ("deston",  816000.0),
    "DihorOtok_Main":  ("vikendi", 816000.0),
    "Savage_Main":     ("sanhok",  408000.0),
    "Chimera_Main":    ("paramo",  306000.0),
    "Summerland_Main": ("karakin", 204000.0),
    "Heaven_Main":     ("haven",   102000.0),
}


def http_get_bytes(url: str, headers: dict, timeout: int = 30, max_retries: int = 4) -> bytes:
    for attempt in range(max_retries):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if "gzip" in enc or raw[:2] == b"\x1f\x8b":
                    return gzip.decompress(raw)
                return raw
        except urllib.error.HTTPError as e:
            if e.code == 429:
                retry_after = e.headers.get("Retry-After")
                wait = float(retry_after) if (retry_after and retry_after.isdigit()) else (8.0 * (attempt + 1))
                wait = min(65.0, max(3.0, wait))
                print(f" [429 限流] 等待 {wait:.1f}s 后重试...", flush=True)
                time.sleep(wait)
                continue
            if e.code in (500, 502, 503, 504) and attempt < max_retries - 1:
                time.sleep(3.0 * (attempt + 1))
                continue
            raise
        except Exception:
            if attempt < max_retries - 1:
                time.sleep(2.5 * (attempt + 1))
                continue
            raise
    raise RuntimeError(f"请求失败（重试耗尽）: {url}")


def api_get_json(url: str, api_key: str, timeout: int = 30) -> dict:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/vnd.api+json",
        "Accept-Encoding": "gzip",
        "User-Agent": "pubg-mortar-fcs-height-builder/1.0",
    }
    raw = http_get_bytes(url, headers=headers, timeout=timeout)
    return json.loads(raw.decode("utf-8"))


def fetch_sample_match_ids(shard: str, api_key: str, windows: int = 5) -> list[str]:
    """从多个历史时间窗口拉取 /samples，尽量覆盖不同轮换地图"""
    now = datetime.now(timezone.utc)
    offsets_days = [None, 2, 5, 8, 11, 13][:max(1, windows)]
    seen = set()
    match_ids = []

    for idx, days_ago in enumerate(offsets_days):
        if days_ago is None:
            url = f"{API_BASE}/{shard}/samples"
            label = "最新"
        else:
            ts = (now - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
            url = f"{API_BASE}/{shard}/samples?filter[createdAt-start]={urllib.parse.quote(ts)}"
            label = f"{days_ago}天前"

        try:
            data = api_get_json(url, api_key)
            items = data.get("data", {}).get("relationships", {}).get("matches", {}).get("data", [])
            added = 0
            for it in items:
                mid = it.get("id")
                if mid and mid not in seen:
                    seen.add(mid)
                    match_ids.append(mid)
                    added += 1
            print(f"[Samples] 窗口({label}): 新增 {added} 场候选对局（累计 {len(match_ids)} 场）", flush=True)
        except Exception as e:
            print(f"[Samples] 窗口({label}) 拉取失败: {e}", flush=True)

        # /samples 计入 10 req/min 限额，间隔 6.5s 避免触发 429
        if idx < len(offsets_days) - 1:
            time.sleep(6.5)

    random.shuffle(match_ids)
    return match_ids


def extract_telemetry_url(match_json: dict) -> str | None:
    for inc in match_json.get("included", []):
        if inc.get("type") == "asset":
            url = inc.get("attributes", {}).get("URL")
            if url:
                return url
    return None


def collect_points_from_telemetry(url: str, max_cm: float, grid: int, buckets: dict[int, list[float]]) -> int:
    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "User-Agent": "pubg-mortar-fcs-height-builder/1.0",
    }
    raw = http_get_bytes(url, headers=headers, timeout=60)
    events = json.loads(raw.decode("utf-8"))

    added = 0
    g_max = grid - 1
    for ev in events:
        if ev.get("_T") != "LogPlayerPosition":
            continue
        common = ev.get("common") or {}
        # isGame >= 1.0 表示安全区已刷出，天然排除出生岛(0)、飞机(0.1)、开局跳伞期(0.5)
        if (common.get("isGame") or 0) < 1.0:
            continue
        if (ev.get("elapsedTime") or 0) < 120:
            continue
        # 仅保留步行状态，排除飞机、跳伞、滑翔机、空中载具等干扰
        if ev.get("vehicle"):
            continue

        ch = ev.get("character") or {}
        if (ch.get("health") or 0) <= 0:
            continue
        loc = ch.get("location")
        if not loc:
            continue

        x = loc.get("x")
        y = loc.get("y")
        z = loc.get("z")
        if x is None or y is None or z is None:
            continue
        if x <= 0 or y <= 0 or x >= max_cm or y >= max_cm:
            continue

        zm = z / 100.0  # 厘米 -> 米
        if zm < -150.0 or zm > 800.0:
            continue

        gx = int(round((x / max_cm) * g_max))
        gy = int(round((y / max_cm) * g_max))
        gx = 0 if gx < 0 else (g_max if gx > g_max else gx)
        gy = 0 if gy < 0 else (g_max if gy > g_max else gy)

        key = gy * grid + gx
        lst = buckets.get(key)
        if lst is None:
            buckets[key] = [zm]
        elif len(lst) < 64:
            lst.append(zm)
        added += 1

    return added


def reconstruct_height_grid( buckets: dict[int, list[float]], grid: int, percentile: float = 15.0, laplace_iters: int = 80, ) -> tuple[np.ndarray, float]:
    """ 从稀疏网格采样重构连续平滑的地面高度网格： 1. 每个有采样的格子取较低分位数（默认 P15）滤除楼顶/二三楼高度，保留地面高度； 2. 空白格子先用最近邻（EDT）初始化； 3. 固定观测格不动，仅对空白区域做拉普拉斯松弛平滑； 4. 轻度高斯平滑消除网格锯齿。 """
    arr = np.full((grid, grid), np.nan, dtype=np.float32)
    for key, vals in buckets.items():
        gy, gx = divmod(key, grid)
        if len(vals) == 1:
            arr[gy, gx] = vals[0]
        elif len(vals) <= 3:
            arr[gy, gx] = float(np.min(vals))
        else:
            arr[gy, gx] = float(np.percentile(vals, percentile))

    known_mask = ~np.isnan(arr)
    coverage = float(np.mean(known_mask)) * 100.0
    if not np.any(known_mask):
        raise ValueError("无有效观测点，无法重构高度网格")

    # 1) 距离变换最近邻填充所有空洞作为初始值
    _, indices = distance_transform_edt(~known_mask, return_indices=True)
    filled = arr[tuple(indices)].astype(np.float32)

    # 2) 拉普拉斯平滑：仅更新未知区域，保持已知实测地面高度不变
    unknown_mask = ~known_mask
    known_vals = arr[known_mask]
    for _ in range(laplace_iters):
        padded = np.pad(filled, 1, mode="edge")
        avg = 0.25 * (
            padded[:-2, 1:-1] +
            padded[2:, 1:-1] +
            padded[1:-1, :-2] +
            padded[1:-1, 2:]
        )
        filled[unknown_mask] = avg[unknown_mask]
        filled[known_mask] = known_vals

    # 3) 轻微高斯平滑，去除约 30m 网格接缝台阶
    smooth = gaussian_filter(filled, sigma=0.65, mode="nearest")
    return smooth, coverage


def save_height_bin(grid_arr: np.ndarray, out_bin: Path) -> tuple[float, float]:
    # 使用极值并保留 0.1m 精度
    min_e = round(float(np.min(grid_arr)), 1)
    max_e = round(float(np.max(grid_arr)), 1)
    if max_e - min_e < 1.0:
        max_e = min_e + 1.0

    norm = np.clip((grid_arr - min_e) / (max_e - min_e), 0.0, 1.0)
    u16 = np.rint(norm * 65535.0).astype("<u2")
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    out_bin.write_bytes(u16.tobytes())
    return min_e, max_e


def main():
    parser = argparse.ArgumentParser(description="从 PUBG 官方 API 遥测自动采集并生成 height.bin")
    parser.add_argument("--shard", default="steam", help="平台分片，默认 steam（可选 kakao/psn/xbox）")
    parser.add_argument("--out", default="heights", help="输出目录，默认 heights")
    parser.add_argument("--grid", type=int, default=256, help="高度网格边长，默认 256（128KB/图）")
    parser.add_argument("--target-matches", type=int, default=20, help="每张地图目标采集对局数，默认 20")
    parser.add_argument("--max-inspect", type=int, default=450, help="最多扫描对局元信息数，默认 450")
    parser.add_argument("--windows", type=int, default=5, help="拉取的历史 samples 时间窗口数，默认 5")
    parser.add_argument("--min-points", type=int, default=3000, help="单张地图生成高度图所需最少采样点，默认 3000")
    parser.add_argument("--maps", default="", help="可选：仅采集指定地图ID（逗号分隔，如 erangel,miramar,rondo）")
    args = parser.parse_args()

    api_key = os.environ.get("PUBG_API_KEY", "").strip()
    if not api_key:
        print("ERROR: 未检测到环境变量 PUBG_API_KEY！", file=sys.stderr)
        print("请先到 https://developer.pubg.com 申请免费 API Key，并配置为仓库 Secret: PUBG_API_KEY。", file=sys.stderr)
        sys.exit(1)

    target_filter = {m.strip().lower() for m in args.maps.split(",") if m.strip()}
    all_map_ids = sorted({v[0] for v in MAP_INFO.values()})
    wanted_maps = [m for m in all_map_ids if (not target_filter or m in target_filter)]

    print(f"=== 开始采集 PUBG 官方 API 高度数据 (shard={args.shard}, grid={args.grid}, target={args.target_matches}场/图) ===", flush=True)
    print(f"目标地图: {', '.join(wanted_maps)}", flush=True)

    match_ids = fetch_sample_match_ids(args.shard, api_key, windows=args.windows)
    if not match_ids:
        print("ERROR: 未从 /samples 获取到任何候选对局，请检查 PUBG_API_KEY 是否有效。", file=sys.stderr)
        sys.exit(1)

    buckets_by_map: dict[str, dict[int, list[float]]] = {m: {} for m in wanted_maps}
    matches_used: dict[str, int] = {m: 0 for m in wanted_maps}
    points_used: dict[str, int] = {m: 0 for m in wanted_maps}

    inspected = 0
    for mid in match_ids:
        if inspected >= args.max_inspect:
            break
        if all(matches_used[m] >= args.target_matches for m in wanted_maps):
            print("所有目标地图均已达到目标对局数，提前结束采集。", flush=True)
            break

        inspected += 1
        try:
            mdata = api_get_json(f"{API_BASE}/{args.shard}/matches/{mid}", api_key, timeout=25)
        except Exception as e:
            if inspected % 25 == 0:
                print(f" [扫描 {inspected}] 获取 match 失败: {e}", flush=True)
            continue

        attrs = mdata.get("data", {}).get("attributes", {})
        if attrs.get("isCustomMatch"):
            continue
        raw_map = attrs.get("mapName")
        if raw_map not in MAP_INFO:
            continue

        map_id, max_cm = MAP_INFO[raw_map]
        if map_id not in buckets_by_map:
            continue
        if matches_used[map_id] >= args.target_matches:
            continue

        t_url = extract_telemetry_url(mdata)
        if not t_url:
            continue

        try:
            pts = collect_points_from_telemetry(t_url, max_cm, args.grid, buckets_by_map[map_id])
            if pts > 0:
                matches_used[map_id] += 1
                points_used[map_id] += pts
                print(
                    f" [{map_id}] +{pts} 点 | 已采 {matches_used[map_id]}/{args.target_matches} 场 "
                    f"| 已覆盖网格 {len(buckets_by_map[map_id])}/{args.grid * args.grid} (扫描 {inspected}/{args.max_inspect})",
                    flush=True,
                )
        except Exception as e:
            print(f" [{map_id}] 遥测解析失败 ({mid}): {e}", flush=True)

        # 轻微节流，保持对官方接口友好
        time.sleep(0.15)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = out_dir / "config.json"
    if cfg_path.exists():
        try:
            config = json.loads(cfg_path.read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                config = {}
        except Exception:
            config = {}
    else:
        config = {}

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    generated = []
    skipped = []

    print("\n================ 高度网格拟合汇总 ================", flush=True)
    for map_id in wanted_maps:
        pts = points_used[map_id]
        used = matches_used[map_id]
        if pts < args.min_points or len(buckets_by_map[map_id]) < 200:
            skipped.append(f"{map_id} ({used}场/{pts}点)")
            print(f" 跳过 {map_id}: 样本不足 ({used} 场, {pts} 点；若已有旧 height.bin 将保持不变)", flush=True)
            continue

        grid_arr, coverage = reconstruct_height_grid(buckets_by_map[map_id], args.grid)
        bin_name = f"{map_id}.bin"
        min_e, max_e = save_height_bin(grid_arr, out_dir / bin_name)
        config[map_id] = {
            "file": bin_name,
            "grid": args.grid,
            "min": min_e,
            "max": max_e,
            "source": "pubg-api-telemetry",
            "matchesUsed": used,
            "sampleCount": pts,
            "coveragePct": round(coverage, 1),
            "updatedAt": now_iso,
        }
        generated.append(map_id)
        print(
            f" [完成] {map_id}: 海拔 {min_e}m ~ {max_e}m | 实测覆盖 {coverage:.1f}% | "
            f"{used} 场 / {pts} 点 -> {out_dir / bin_name}",
            flush=True,
        )

    cfg_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已保存配置: {cfg_path}", flush=True)
    print(f"本次生成 ({len(generated)}): {', '.join(generated) if generated else '无'}", flush=True)
    if skipped:
        print(f"本次跳过 ({len(skipped)}): {', '.join(skipped)}", flush=True)

    if not generated and not config:
        print("ERROR: 没有任何地图成功生成高度数据，请检查 API Key 或适当调大 --max-inspect。", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
