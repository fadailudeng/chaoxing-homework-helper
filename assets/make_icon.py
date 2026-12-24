"""根据原图生成应用图标和 Windows 多尺寸图标。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = ROOT / "assets" / "奇迹制造.png"
OUT_PNG = ROOT / "assets" / "app_icon.png"
OUT_ICO = ROOT / "assets" / "app.ico"

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

PH_BG = (47, 111, 189)
PH_FG = (255, 255, 255)


def _non_white_box(arr) -> tuple[int, int, int, int]:
    mask = (arr < 235).any(axis=2)
    ys, xs = np.where(mask)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def _blue_box(arr) -> tuple[int, int, int, int] | None:
    """计算图案的裁剪范围。"""
    r = arr[:, :, 0].astype(int)
    g = arr[:, :, 1].astype(int)
    b = arr[:, :, 2].astype(int)
    mask = (b > 190) & (b - r > 40) & (g > 150)
    ys, xs = np.where(mask)
    if len(xs) < 100:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def _square_around(cx: float, cy: float, half: float) -> tuple[int, int, int, int]:
    return (round(cx - half), round(cy - half), round(cx + half), round(cy + half))


def _circle_alpha(size: int, ratio: float = 1.0) -> Image.Image:
    """生成圆形透明蒙版。"""
    big = size * 4
    mask = Image.new("L", (big, big), 0)
    c = big / 2
    r = c * ratio
    ImageDraw.Draw(mask).ellipse((c - r, c - r, c + r, c + r), fill=255)
    return mask.resize((size, size), Image.LANCZOS)


def build_icon(src: Path, pad: float, size: int, circle: bool, ring: str = "outer") -> Image.Image:
    im = Image.open(src).convert("RGB")
    arr = np.array(im)

    ox0, oy0, ox1, oy1 = _non_white_box(arr)
    ocx, ocy = (ox0 + ox1) / 2, (oy0 + oy1) / 2
    orad = max(ox1 - ox0, oy1 - oy0) / 2
    print(f"外圆：直径 {orad * 2:.0f}px  圆心 ({ocx:.0f}, {ocy:.0f})  原图 {im.size}")

    if ring == "outer":
        cx, cy, rad = ocx, ocy, orad
        print("裁切范围：整个徽标（含外圈圆环）")
    else:
        inner = _blue_box(arr)
        if inner is None:
            print("未识别浅蓝色背景，采用外圆半径的 78% 作为内圆半径。")
            cx, cy, rad = ocx, ocy, orad * 0.78
        else:
            ix0, iy0, ix1, iy1 = inner
            cx, cy = (ix0 + ix1) / 2, (iy0 + iy1) / 2
            rad = max(ix1 - ix0, iy1 - iy0) / 2
        print(f"裁切范围：中间图案  直径 {rad * 2:.0f}px  占外圆半径 {rad / orad:.3f}")

    half = rad * (1.0 + pad)
    box = _square_around(cx, cy, half)
    print(f"裁切框：{box}（边长 {box[2] - box[0]}px，外扩 {pad:.1%}）")

    canvas = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), (255, 255, 255))
    canvas.paste(im.crop(box), (0, 0))
    out = canvas.resize((size, size), Image.LANCZOS).convert("RGBA")
    if circle:
        # 圆环与图标边缘对齐。
        out.putalpha(_circle_alpha(size, ratio=1.0 / (1.0 + pad)))
    return out


def build_placeholder(size: int) -> Image.Image:
    """缺少原图时生成清单图标。"""
    big = size * 4          # 用四倍分辨率绘制后缩小，减少边缘锯齿。
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    pad = big * 0.04
    d.ellipse((pad, pad, big - pad, big - pad), fill=PH_BG)

    w, h = big * 0.40, big * 0.46
    x0, y0 = (big - w) / 2, (big - h) / 2
    x1, y1 = x0 + w, y0 + h
    rad = big * 0.045
    d.rounded_rectangle((x0, y0, x1, y1), radius=rad, fill=PH_FG)

    line_h = big * 0.035
    gap = big * 0.075
    ly = y0 + h * 0.30
    for i in range(3):
        lw = w * (0.62 if i == 2 else 0.86)
        d.rounded_rectangle(
            (x0 + w * 0.12, ly - line_h / 2, x0 + w * 0.12 + lw, ly + line_h / 2),
            radius=line_h / 2, fill=PH_BG,
        )
        ly += gap

    return img.resize((size, size), Image.LANCZOS)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    ap = argparse.ArgumentParser(description="生成应用图标（默认从原图裁剪）")
    ap.add_argument("--src", default=str(DEFAULT_SRC), help="原图路径")
    ap.add_argument("--ring", choices=["outer", "inner"], default="outer",
                    help="outer 保留外圈（默认），inner 只取中心图案")
    ap.add_argument("--pad", type=float, default=0.012,
                    help="裁切框比所选圆外扩多少（默认 0.012）")
    ap.add_argument("--size", type=int, default=512, help="PNG 边长")
    ap.add_argument("--no-circle", action="store_true", help="不裁成圆形（保留方角）")
    ap.add_argument("--placeholder", action="store_true",
                    help="生成清单图标")
    args = ap.parse_args()

    if args.placeholder:
        icon = build_placeholder(args.size)
        print("已绘制清单图标")
    else:
        src = Path(args.src)
        if not src.exists():
            print(f"找不到原图：{src}")
            print("生成占位图标可运行 "
                  "python assets/make_icon.py --placeholder")
            return 1

        global np
        import numpy as np  # noqa: PLC0415  仅裁剪原图时需要 NumPy

        icon = build_icon(src, args.pad, args.size, circle=not args.no_circle, ring=args.ring)

    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    icon.save(OUT_PNG)
    print(f"已生成 PNG：{OUT_PNG}  ({args.size}×{args.size})")

    icon.save(OUT_ICO, format="ICO", sizes=ICO_SIZES)
    print(f"已生成 ICO：{OUT_ICO}  ({len(ICO_SIZES)} 种尺寸: "
          + ", ".join(f"{w}×{h}" for w, h in ICO_SIZES) + ")")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
