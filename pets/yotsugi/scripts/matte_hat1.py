"""帽子1（高清）抠图：区域化形态学清理 + 平滑 alpha。

- 耳朵区（细尖）只做半径 1 的开闭，保住耳尖
- 球体区做半径 2-3 的开闭，抹掉压在边上的头发残渣与缺口
- alpha 用模糊 + smoothstep，边缘是平滑曲线而不是像素阶梯
- 边缘颜色用最近内部色外扩，去白底溢色
"""
import numpy as np
from PIL import Image, ImageFilter

from matte import flood, fill_holes, morph, components

SRC = "/home/wyatt/图片/插件帽子/帽子1.png"
CROP = (500, 78, 960, 500)
SEED = (320, 232)
import os
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build")
os.makedirs(OUT, exist_ok=True)
SPLIT = 150           # 该行以上算耳朵区（y），以下算球体区

im = Image.open(SRC).convert("RGB").crop(CROP)
W, H = im.size
a = np.asarray(im).astype(np.float32)
R, G, B = a[..., 0], a[..., 1], a[..., 2]
mx = a.max(axis=2)
mn = a.min(axis=2)
warmish = (R >= B - 4) & (R >= 40) & ((mx - mn) > 10) & (mn < 238)
mask = fill_holes(flood(warmish, SEED, H, W))
mask = components(mask, 500)
print("原始 mask", int(mask.sum()))

rows = np.arange(H)[:, None]
upper = mask & (rows < SPLIT)
lower = mask & (rows >= SPLIT)
upper = morph(morph(upper, 3, "erode"), 3, "dilate")
upper = morph(morph(upper, 3, "dilate"), 3, "erode")
lower = morph(morph(lower, 5, "erode"), 5, "dilate")      # 开运算 r=2：去细刺
lower = morph(morph(lower, 7, "dilate"), 7, "erode")      # 闭运算 r=3：补缺口
mask = fill_holes(components(upper | lower, 500))
# 全局再做一次很轻的闭运算，抹平区域接缝
mask = morph(morph(mask, 3, "dilate"), 3, "erode")
mask = fill_holes(components(mask, 500))
print("清理后 mask", int(mask.sum()))

blur = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.3))).astype(np.float32) / 255.0
alpha = np.clip((blur - 0.33) / (0.72 - 0.33), 0.0, 1.0)
alpha = alpha * alpha * (3 - 2 * alpha)
alpha[alpha < 0.02] = 0.0

inner = morph(mask, 7, "erode")
F = a.copy()
have = inner.copy()
todo = [tuple(p) for p in np.argwhere((alpha > 0) & ~have)]
for _ in range(12):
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
print("边缘未取色像素", len(todo))

rgb = np.where(inner[..., None], a, F)
rgba = np.dstack([rgb, alpha * 255.0]).astype(np.uint8)
img = Image.fromarray(rgba, "RGBA")
ys, xs = np.nonzero(alpha > 0.08)
box = (max(0, xs.min() - 2), max(0, ys.min() - 2), min(W, xs.max() + 3), min(H, ys.max() + 3))
img = img.crop(box)
img.save(f"{OUT}/hat_best.png")
print("cutout", img.size, "半透明占比 %.2f%%" % (((np.asarray(img)[..., 3] > 0) & (np.asarray(img)[..., 3] < 250)).mean() * 100))

arr = np.asarray(img).astype(np.float32)
h, w = arr.shape[:2]
yy, xx = np.mgrid[0:h, 0:w]
al = arr[..., 3:4] / 255.0
checker = (((xx // 10 + yy // 10) % 2) * 46 + 186).astype(np.float32)
tiles = [arr[..., :3] * al + np.dstack([checker] * 3) * (1 - al),
         arr[..., :3] * al + np.array([90, 120, 160], np.float32)[None, None, :] * (1 - al),
         arr[..., :3] * al + np.array([243, 243, 241], np.float32)[None, None, :] * (1 - al)]
Image.fromarray(np.hstack([t.astype(np.uint8) for t in tiles])).save(f"{OUT}/hat_best_preview.jpg", quality=94, subsampling=0)


def zoom(box, name, f=4):
    c = img.crop(box)
    c = c.resize((c.width * f, c.height * f), Image.NEAREST)
    bg = Image.new("RGBA", c.size, (90, 120, 160, 255))
    bg.alpha_composite(c)
    bg.convert("RGB").save(f"{OUT}/{name}", quality=93, subsampling=0)


zoom((280, 210, 422, 330), "b_right.jpg")
zoom((30, 290, 240, 376), "b_bottom.jpg")
zoom((0, 40, 120, 180), "b_lear.jpg")
print("done")
