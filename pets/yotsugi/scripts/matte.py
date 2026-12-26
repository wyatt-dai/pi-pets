"""通用抠图：把「帽子」从参考图里抠出来（保留原画明暗与线条），输出平滑 alpha 的 RGBA。

用法：python3 matte.py <src.png> <crop x0,y0,x1,y1> <seed_y,seed_x> <out_prefix> [白底]

步骤：暖色连通块（排除青蓝头发与白底）→ 填洞 → 去碎点 → 轻微开闭 → 几何 alpha（模糊+smoothstep）
     → 边缘颜色用最近内部色外扩（去溢色）。
"""
import sys
import numpy as np
from PIL import Image, ImageFilter
from collections import deque

OUT_ROOT = "/home/wyatt/.pi-desktop/scratch/4fe175ee-df33-44f8-b710-e36b905f2c1a/pet"


def flood(m, seed, H, W):
    out = np.zeros_like(m)
    if not m[seed]:
        return out
    out[seed] = True
    st = deque([seed])
    nb = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
    while st:
        y, x = st.popleft()
        for dy, dx in nb:
            ny, nx = y + dy, x + dx
            if 0 <= ny < H and 0 <= nx < W and m[ny, nx] and not out[ny, nx]:
                out[ny, nx] = True
                st.append((ny, nx))
    return out


def fill_holes(m):
    h, w = m.shape
    bg = np.zeros_like(m)
    st = []
    for x in range(w):
        for y in (0, h - 1):
            if not m[y, x] and not bg[y, x]:
                bg[y, x] = True
                st.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if not m[y, x] and not bg[y, x]:
                bg[y, x] = True
                st.append((y, x))
    while st:
        y, x = st.pop()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not m[ny, nx] and not bg[ny, nx]:
                bg[ny, nx] = True
                st.append((ny, nx))
    return ~bg


def morph(m, k, op):
    img = Image.fromarray((m * 255).astype(np.uint8))
    img = img.filter(ImageFilter.MinFilter(k) if op == "erode" else ImageFilter.MaxFilter(k))
    return np.asarray(img) > 127


def components(m, min_area):
    h, w = m.shape
    seen = np.zeros((h, w), bool)
    out = np.zeros_like(m)
    for y in range(h):
        for x in range(w):
            if m[y, x] and not seen[y, x]:
                st = deque([(y, x)])
                seen[y, x] = True
                pts = [(y, x)]
                while st:
                    yy, xx = st.popleft()
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = yy + dy, xx + dx
                        if 0 <= ny < h and 0 <= nx < w and m[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            st.append((ny, nx))
                            pts.append((ny, nx))
                if len(pts) >= min_area:
                    for p in pts:
                        out[p] = True
    return out


def extract(src, crop, seed, prefix, white_bg=False, open_close=True):
    im = Image.open(src).convert("RGB").crop(crop)
    W, H = im.size
    a = np.asarray(im).astype(np.float32)
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    warmish = (R >= B - 4) & (R >= 40) & ((mx - mn) > 10)
    if white_bg:
        warmish &= mn < 238
    mask = fill_holes(flood(warmish, seed, H, W))
    mask = components(mask, 500)
    if open_close:
        mask = morph(morph(mask, 3, "erode"), 3, "dilate")
        mask = morph(morph(mask, 3, "dilate"), 3, "erode")
        mask = fill_holes(components(mask, 500))
    print(f"[{prefix}] mask 面积 {int(mask.sum())}  裁切框 {crop}")

    blur = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))).astype(np.float32) / 255.0
    alpha = np.clip((blur - 0.30) / (0.68 - 0.30), 0.0, 1.0)
    alpha = alpha * alpha * (3 - 2 * alpha)
    alpha[alpha < 0.02] = 0.0

    inner = morph(mask, 5, "erode")
    F = a.copy()
    have = inner.copy()
    todo = [tuple(p) for p in np.argwhere((alpha > 0) & ~have)]
    for _ in range(10):
        if not todo:
            break
        upd, nxt = [], []
        for y, x in todo:
            acc = np.zeros(3, np.float32)
            n = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < H and 0 <= nx < W and have[ny, nx]:
                        acc += F[ny, nx]
                        n += 1
            if n:
                upd.append((y, x, acc / n))
            else:
                nxt.append((y, x))
        for y, x, v in upd:
            F[y, x] = v
            have[y, x] = True
        todo = nxt
    rgb = np.where(inner[..., None], a, F)
    rgba = np.dstack([rgb, alpha * 255.0]).astype(np.uint8)
    img = Image.fromarray(rgba, "RGBA")
    ys, xs = np.nonzero(alpha > 0.08)
    box = (max(0, xs.min() - 2), max(0, ys.min() - 2), min(W, xs.max() + 3), min(H, ys.max() + 3))
    img = img.crop(box)
    img.save(f"{OUT_ROOT}/hat_{prefix}.png")
    print(f"[{prefix}] cutout {img.size}  半透明占比 {((np.asarray(img)[...,3]>0)&(np.asarray(img)[...,3]<250)).mean()*100:.2f}%")

    arr = np.asarray(img).astype(np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    al = arr[..., 3:4] / 255.0
    checker = (((xx // 10 + yy // 10) % 2) * 46 + 186).astype(np.float32)
    bg = (90, 120, 160) if white_bg else (70, 120, 200)
    tiles = [arr[..., :3] * al + np.dstack([checker] * 3) * (1 - al),
             arr[..., :3] * al + np.array(bg, np.float32)[None, None, :] * (1 - al),
             arr[..., :3] * al + np.array([243, 243, 241], np.float32)[None, None, :] * (1 - al)]
    Image.fromarray(np.hstack([t.astype(np.uint8) for t in tiles])).save(
        f"{OUT_ROOT}/hat_{prefix}_preview.jpg", quality=94, subsampling=0)
    return img


if __name__ == "__main__":
    src = sys.argv[1]
    crop = tuple(int(v) for v in sys.argv[2].split(","))
    seed = tuple(int(v) for v in sys.argv[3].split(","))
    prefix = sys.argv[4]
    white_bg = len(sys.argv) > 5 and sys.argv[5] == "white"
    extract(src, crop, seed, prefix, white_bg)
