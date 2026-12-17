#!/usr/bin/env python3
"""
PUBG 地图超清瓦片金字塔 + 可选高度网格生成脚本
依赖: pip install pillow
"""
import argparse
import json
import math
import struct
from pathlib import Path
from PIL import Image

# 解除大图保护限制，防止 8K/16K 原图触发 DecompressionBombError
Image.MAX_IMAGE_PIXELS = None

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


def prepare_rgb(img: Image.Image, bg_color=(7, 10, 14)) -> Image.Image:
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (*bg_color, 255))
        return Image.alpha_composite(bg, rgba).convert("RGB")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def generate_tiles(
    src_path: Path,
    out_dir: Path,
    tile_size: int = 512,
    fmt: str = "webp",
    quality: int = 82,
    bg_color=(7, 10, 14),
):
    print(f"[1/3] 读取原图: {src_path}")
    img = prepare_rgb(Image.open(src_path), bg_color=bg_color)
    orig_w, orig_h = img.size
    max_dim = max(orig_w, orig_h)
    max_zoom = max(0, math.ceil(math.log2(max_dim / tile_size)))
    canvas_size = tile_size * (2 ** max_zoom)

    if orig_w == canvas_size and orig_h == canvas_size:
        base_canvas = img
    else:
        print(f"      原图 {orig_w}x{orig_h}，对齐画布为 {canvas_size}x{canvas_size} (maxZoom={max_zoom})")
        base_canvas = Image.new("RGB", (canvas_size, canvas_size), bg_color)
        base_canvas.paste(img, (0, 0))

    tiles_root = out_dir / "tiles"
    ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else "webp"
    total_tiles = 0
    total_bytes = 0

    print(f"[2/3] 生成 {tile_size}px {ext.upper()} 瓦片 (z0..z{max_zoom}) ...")
    for z in range(max_zoom, -1, -1):
        level_size = tile_size * (2 ** z)
        if level_size == canvas_size:
            level_img = base_canvas
        else:
            level_img = base_canvas.resize((level_size, level_size), resample=RESAMPLE_LANCZOS)

        valid_w = math.ceil(orig_w * level_size / canvas_size)
        valid_h = math.ceil(orig_h * level_size / canvas_size)
        cols = math.ceil(valid_w / tile_size)
        rows = math.ceil(valid_h / tile_size)

        level_count = 0
        for x in range(cols):
            col_dir = tiles_root / str(z) / str(x)
            col_dir.mkdir(parents=True, exist_ok=True)
            for y in range(rows):
                box = (x * tile_size, y * tile_size, (x + 1) * tile_size, (y + 1) * tile_size)
                tile = level_img.crop(box)
                out_file = col_dir / f"{y}.{ext}"
                if ext == "webp":
                    tile.save(out_file, format="WEBP", quality=quality, method=4)
                else:
                    tile.save(out_file, format="JPEG", quality=quality, optimize=True)
                total_tiles += 1
                level_count += 1
                total_bytes += out_file.stat().st_size

        print(f"      z{z}: {cols}x{rows} ({level_count} 张)")

    print(f"      完成: 共 {total_tiles} 张瓦片, 总体积约 {total_bytes / (1024 * 1024):.2f} MB")
    return orig_w, orig_h, canvas_size, max_zoom, ext


def convert_heightmap(
    height_path: Path,
    out_dir: Path,
    grid_size: int = 512,
    min_elev: float = 0.0,
    max_elev: float = 300.0,
):
    print(f"[高度图] 转换 {height_path} -> height.bin ({grid_size}x{grid_size} uint16) ...")
    himg = Image.open(height_path)
    if himg.mode in ("I;16", "I;16B", "I;16L", "I;16N"):
        max_raw = 65535.0
    elif himg.mode == "I":
        extrema = himg.getextrema()
        max_raw = 65535.0 if (extrema and extrema[1] > 255) else 255.0
    else:
        himg = himg.convert("L")
        max_raw = 255.0

    # 先转为浮点模式再缩放，确保各版本 Pillow 均支持双线性插值
    himg = himg.convert("F").resize((grid_size, grid_size), resample=RESAMPLE_BILINEAR)
    raw = list(himg.getdata())
    vals = [max(0, min(65535, int(round((v / max_raw) * 65535.0)))) for v in raw]

    out_dir.mkdir(parents=True, exist_ok=True)
    out_bin = out_dir / "height.bin"
    out_bin.write_bytes(struct.pack("<" + "H" * len(vals), *vals))
    print(f"         已生成 {out_bin} ({out_bin.stat().st_size / 1024:.1f} KB)")
    return {"file": "height.bin", "grid": grid_size, "min": min_elev, "max": max_elev}


def update_manifest(out_root: Path, entry: dict):
    manifest_path = out_root / "manifest.json"
    if manifest_path.exists():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "maps" not in data:
            data = {"version": 1, "maps": []}
    else:
        data = {"version": 1, "maps": []}

    maps = data["maps"]
    idx = next((i for i, m in enumerate(maps) if m.get("id") == entry["id"]), None)
    if idx is None:
        maps.append(entry)
    else:
        maps[idx] = entry

    manifest_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[3/3] 已更新清单: {manifest_path}")


def main():
    parser = argparse.ArgumentParser(description="生成 PUBG Leaflet 超清瓦片金字塔")
    parser.add_argument("--id", required=True, help="地图英文 ID，例如 erangel / miramar")
    parser.add_argument("--name", required=True, help="显示名称，例如 '艾伦格 Erangel'")
    parser.add_argument("--input", required=True, help="官方高清底图 PNG/JPG 路径")
    parser.add_argument("--size", type=int, required=True, help="地图真实边长（米），例如 8000 / 4000 / 2000")
    parser.add_argument("--out", default="maps", help="输出根目录，默认 maps")
    parser.add_argument("--tile-size", type=int, default=512, help="瓦片像素大小，推荐 512")
    parser.add_argument("--format", default="webp", choices=["webp", "jpg"], help="瓦片格式")
    parser.add_argument("--quality", type=int, default=82, help="压缩质量 (1-100)，默认 82")
    parser.add_argument("--version-note", default="", help="可选：底图版本备注，例如 api-assets 31.2")
    parser.add_argument("--heightmap", help="可选：灰度高度图路径（支持 16-bit/8-bit PNG）")
    parser.add_argument("--elev-grid", type=int, default=512, help="height.bin 网格边长，默认 512")
    parser.add_argument("--min-elev", type=float, default=0.0, help="灰度 0 对应的最低海拔（米）")
    parser.add_argument("--max-elev", type=float, default=300.0, help="灰度最大值对应的最高海拔（米）")
    args = parser.parse_args()

    out_root = Path(args.out)
    map_dir = out_root / args.id
    orig_w, orig_h, canvas_size, max_zoom, ext = generate_tiles(
        src_path=Path(args.input),
        out_dir=map_dir,
        tile_size=args.tile_size,
        fmt=args.format,
        quality=args.quality,
    )

    entry = {
        "id": args.id,
        "name": args.name,
        "mapSize": args.size,
        "tileSize": args.tile_size,
        "maxZoom": max_zoom,
        "origW": orig_w,
        "origH": orig_h,
        "canvasSize": canvas_size,
        "format": ext,
        "versionNote": args.version_note,
    }

    if args.heightmap:
        entry["elevation"] = convert_heightmap(
            height_path=Path(args.heightmap),
            out_dir=map_dir,
            grid_size=args.elev_grid,
            min_elev=args.min_elev,
            max_elev=args.max_elev,
        )

    update_manifest(out_root, entry)
    print("\n全部完成。本地预览请在项目根目录运行: python -m http.server 8080")


if __name__ == "__main__":
    main()
