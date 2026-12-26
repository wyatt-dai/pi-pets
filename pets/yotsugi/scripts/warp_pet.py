"""把抠好的帽子（原画明暗 + 高清线条）做成 pi-pets 图集（8x9，每帧 192x208）。

不用分件拼贴，而是**一张连续的位移场**：
  - 球体：挤压拉伸（横向缩放随高度衰减）、弓弯、倾斜、竖直位移
  - 耳朵：绕「结」的枢轴按 r^1.15 逐段扭转（甩尾），权重在球体顶缘上方平滑过渡到 1
  - 权重是连续场，所以耳朵与球体之间不会出现接缝或破洞

每帧用解析反向映射把目标像素映回原画采样（双线性），源/目标分辨率一致（SS 自适应），
所以既有原画的明暗细节，又是真正的形变（不是整图平移）。

单位：球体宽度 = 1，y 向上，锚点 = 球体底部中心。
"""
import hashlib
import json
import math
import os
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "hat_best.png")
W, H = 192, 208
ANCHOR_X, ANCHOR_Y = 96.0, 182.0
SAFE = 5

# —— 原画几何（像素坐标，均为脚本实测/拟合）——
BALL_CX, BALL_CY, BALL_A, BALL_B, BALL_TH = 220.0, 314.0, 134.0, 82.0, 0.0   # 球体椭圆（拟合：球几乎不被带动）
KNOT = (188.0, 213.0)          # 结的中心（耳朵枢轴）
BALL_SPAN_Y = 250              # 该行以下只有球体（用于量球宽）
BOTTOM_Y = 373.0

src = Image.open(SRC).convert("RGBA")
sa = np.asarray(src).astype(np.float32)
SH, SW = sa.shape[:2]
alpha_full = sa[..., 3]

yy, xx = np.mgrid[0:SH, 0:SW]
sil = alpha_full > 8

# 球体宽度 = 下半部最宽一行的宽度；锚点取球心 x 与剪影最低点
rows = sil & (yy >= BALL_SPAN_Y)
ys_b, xs_b = np.nonzero(rows)
WB = float(xs_b.max() - xs_b.min() + 1)
AX = BALL_CX
AY = BOTTOM_Y
print("球宽 %.1fpx 锚点(%.1f, %.1f) 画布 %dx%d → %.2f x %.2f 单位"
      % (WB, AX, AY, SW, SH, SW / WB, SH / WB))

PIV = ((KNOT[0] - AX) / WB, (AY - KNOT[1]) / WB)
C = ((BALL_CX - AX) / WB, (AY - BALL_CY) / WB)
AB = (BALL_A / WB, BALL_B / WB)
TH = math.radians(BALL_TH)
su = (xx - AX) / WB
sv = (AY - yy) / WB
RMAX = float(np.hypot(su - PIV[0], sv - PIV[1])[sil].max())
print("枢轴(单位) (%.3f, %.3f)  球心 (%.3f, %.3f)  半轴 (%.3f, %.3f)  倾角 %.0f°  最远半径 %.2f"
      % (PIV[0], PIV[1], C[0], C[1], AB[0], AB[1], BALL_TH, RMAX))

# 预乘源图（略微预模糊，抗锯齿更干净）
pm = sa.copy()
pm[..., :3] *= (pm[..., 3:4] / 255.0)
pm /= 255.0
PM_BLUR = np.asarray(Image.fromarray((pm * 255).astype(np.uint8), "RGBA")
                     .filter(ImageFilter.GaussianBlur(0.45))).astype(np.float32) / 255.0


def sample(sx, sy):
    """双线性采样预乘源图。"""
    x0 = np.floor(sx).astype(np.int32)
    y0 = np.floor(sy).astype(np.int32)
    fx = (sx - x0)[..., None]
    fy = (sy - y0)[..., None]
    out = np.zeros(sx.shape + (4,), np.float32)
    for dy in (0, 1):
        for dx in (0, 1):
            xi = np.clip(x0 + dx, 0, SW - 1)
            yi = np.clip(y0 + dy, 0, SH - 1)
            w = (fx if dx else 1 - fx) * (fy if dy else 1 - fy)
            out += PM_BLUR[yi, xi] * w
    inside = (sx >= 0) & (sx <= SW - 1) & (sy >= 0) & (sy <= SH - 1)
    out *= inside[..., None]
    return out


def smoothstep(x):
    t = np.clip(x, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ear_weight(u, v):
    """连续权重：球体内 0，结附近保持 0，耳朵区域 → 1。"""
    du = u - C[0]
    dv = v - C[1]
    ur = du * math.cos(TH) - dv * math.sin(TH)
    vr = du * math.sin(TH) + dv * math.cos(TH)
    e = np.sqrt((ur / AB[0]) ** 2 + (vr / AB[1]) ** 2)
    w_ell = smoothstep((e - 1.0) / 0.32)
    r_knot = np.hypot(u - PIV[0], v - PIV[1])
    w_knot = smoothstep((r_knot - 0.07) / 0.09)
    return w_ell * w_knot


class Pose:
    def __init__(self, dy=0.0, sx=1.0, sy=1.0, tilt=0.0, bend=0.0,
                 flare=0.0, flare_l=None, flare_r=None, ear_stretch=1.0,
                 shadow=1.0, stars=0.0, star_rot=0.0):
        self.dy, self.sx, self.sy = dy, sx, sy
        self.tilt, self.bend = tilt, bend
        self.flare = flare
        self.flare_l = None if flare_l is None else flare_l
        self.flare_r = None if flare_r is None else flare_r
        self.ear_stretch = ear_stretch
        self.shadow, self.stars, self.star_rot = shadow, stars, star_rot


def sx_local(v, sx):
    return 1.0 + (sx - 1.0) * 0.85 * (1.14 - 0.52 * np.clip(v, 0.0, 1.8))


def tilt_bend_inverse(u_out, v_out, pose):
    """先还原「倾斜 + 竖直位移 + 弓弯」，返回压缩前的目标坐标。"""
    v = v_out + pose.dy
    th = math.radians(-pose.tilt)
    cs, sn = math.cos(th), math.sin(th)
    u1 = u_out * cs - v * sn
    v1 = u_out * sn + v * cs
    u2 = u1 - pose.bend * np.clip(v1, 0.0, 1.6) ** 2
    return u2, v1


def ear_inverse2(u_s, v_s, pose, iters=3):
    """耳朵旋转 + 拉伸的逆（旋转保半径）。"""
    pu, pv = u_s - PIV[0], v_s - PIV[1]
    p_u, p_v = u_s.copy(), v_s.copy()
    for _ in range(iters):
        w = ear_weight(p_u, p_v)
        side = np.tanh((p_u - PIV[0]) / 0.18)
        if pose.flare_l is not None or pose.flare_r is not None:
            fl = pose.flare_l if pose.flare_l is not None else pose.flare
            fr = pose.flare_r if pose.flare_r is not None else -pose.flare
            ang = np.where(p_u < PIV[0], fl, fr)
        else:
            ang = -pose.flare * side
        r = np.hypot(p_u - PIV[0], p_v - PIV[1])
        theta = np.radians(16.0) * ang * w * np.clip(r / RMAX, 0.0, 1.3) ** 1.15
        k = 1.0 + (pose.ear_stretch - 1.0) * w
        ct, st = np.cos(-theta), np.sin(-theta)
        p_u = PIV[0] + (pu * ct - pv * st) / k
        p_v = PIV[1] + (pu * st + pv * ct) / k
    return p_u, p_v


def blended_inverse(u_t, v_t, pose, iters=4):
    """挤压拉伸只压在球体上；耳朵跟着结的位移走、保持自身长度（再叠加甩尾）。"""
    sy, sx = pose.sy, pose.sx
    v_ball = v_t / sy
    u_ball = u_t / sx_local(v_ball, sx)
    vt = PIV[1]                                  # 结的高度：耳朵跟随这里的位移
    sxl_top = sx_local(vt, sx)
    u_e = u_t / sxl_top
    v_e = v_t - (sy - 1.0) * vt
    pe_u, pe_v = ear_inverse2(u_e, v_e, pose)
    p_u, p_v = u_ball.copy(), v_ball.copy()
    for _ in range(iters):
        w = ear_weight(p_u, p_v)
        p_u = (1 - w) * u_ball + w * pe_u
        p_v = (1 - w) * v_ball + w * pe_v
    return p_u, p_v


def ear_inverse(u_s, v_s, pose, iters=3):
    """把「已扭转」的位置反映射回原画位置：固定点迭代（旋转保半径，收敛很快）。"""
    pu, pv = u_s - PIV[0], v_s - PIV[1]
    p_u, p_v = u_s.copy(), v_s.copy()
    base = 16.0
    for _ in range(iters):
        w = ear_weight(p_u, p_v)
        side = np.tanh((p_u - PIV[0]) / 0.18)                  # 左 -1 / 右 +1
        if pose.flare_l is not None or pose.flare_r is not None:
            fl = pose.flare_l if pose.flare_l is not None else pose.flare
            fr = pose.flare_r if pose.flare_r is not None else -pose.flare
            ang = np.where(p_u < PIV[0], fl, fr)
        else:
            ang = -pose.flare * side                            # 左耳逆时针外张，右耳顺时针
        r = np.hypot(p_u - PIV[0], p_v - PIV[1])
        theta = np.radians(base) * ang * w * np.clip(r / RMAX, 0.0, 1.3) ** 1.15
        k = 1.0 + (pose.ear_stretch - 1.0) * w
        ct, st = np.cos(-theta), np.sin(-theta)
        p_u = PIV[0] + (pu * ct - pv * st) / k
        p_v = PIV[1] + (pu * st + pv * ct) / k
    return p_u, p_v


def premul_resize(im, size):
    arr = np.asarray(im).astype(np.float32) / 255.0
    a = arr[..., 3:4]
    pmv = np.dstack([arr[..., :3] * a, a])
    out = np.asarray(Image.fromarray((pmv * 255).astype(np.uint8), "RGBA").resize(size, Image.LANCZOS)).astype(np.float32) / 255.0
    oa = np.maximum(out[..., 3:4], 1e-4)
    straight = np.clip(out[..., :3] / oa, 0, 1)
    return Image.fromarray((np.dstack([straight, np.clip(out[..., 3:4], 0, 1)]) * 255).astype(np.uint8), "RGBA")


GOLD = (255, 214, 92)
GOLD_D = (240, 166, 40)


def star(d, cx, cy, r, rot, SS):
    pts = []
    for i in range(8):
        ang = math.radians(rot + i * 45)
        rad = r if i % 2 == 0 else r * 0.34
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=GOLD)
    d.line(pts + [pts[0]], fill=GOLD_D, width=max(1, int(SS * 0.9)), joint="curve")


def pick_star_spots(ink, count):
    radii = [(11, 0), (9, 22), (7, 12), (8, 30)]
    lefts, rights = [], []
    for y in range(18, 120, 2):
        for x in range(18, W - 18, 2):
            ok = True
            for r, _ in radii[:count]:
                r0 = r + 4
                if x - r0 < 0 or y - r0 < 0 or x + r0 >= W or y + r0 >= H or ink[y - r0:y + r0 + 1, x - r0:x + r0 + 1].any():
                    ok = False
                    break
            if ok:
                (lefts if x < 96 else rights).append((x, y))
    if not lefts or not rights:
        return []
    best, best_score = None, None
    for (lx, ly) in lefts:
        for (rx, ry) in rights:
            if abs(rx - (W - 1 - lx)) > 6 or abs(ly - ry) > 8:
                continue
            score = abs(rx - (W - 1 - lx)) * 2 + abs(ly - ry) * 2 + (ly + ry) * 0.15
            if best_score is None or score < best_score:
                best, best_score = ((lx, ly), (rx, ry)), score
    if best is None:
        best = (lefts[0], rights[0])
    out = []
    for i in range(count):
        x, y = best[i % 2]
        r, rot = radii[i % len(radii)]
        if i == 2:
            x, y = best[0][0] + 4, max(16, best[0][1] - 20)
            if ink[max(0, y - 15):y + 16, max(0, x - 15):x + 16].any():
                x, y = best[1][0] - 4, max(16, best[1][1] - 22)
        out.append((x, y, r, rot))
    return out


def margins(frame):
    a = np.asarray(frame)[..., 3] > 8
    ys, xs = np.nonzero(a)
    if not len(xs):
        return (W, H, W, H)
    return (int(xs.min()), int(ys.min()), W - 1 - int(xs.max()), H - 1 - int(ys.max()))


def render(pose, unit, SS, stars=True):
    fw, fh = W * SS, H * SS
    ax, ay = ANCHOR_X * SS, ANCHOR_Y * SS
    ppu = unit * SS
    gy, gx = np.mgrid[0:fh, 0:fw].astype(np.float32)
    u_out = (gx - ax) / ppu
    v_out = (ay - gy) / ppu

    u_t, v_t = tilt_bend_inverse(u_out, v_out, pose)
    u, v = blended_inverse(u_t, v_t, pose)
    samp = sample(AX + u * WB, AY - v * WB)

    # —— 影子 ——
    if pose.shadow > 0.02:
        sh = Image.new("L", (fw, fh), 0)
        w = 0.60 * ppu * (0.55 + 0.45 * pose.shadow)
        cy = ay + 0.045 * ppu
        hh = 0.050 * ppu * (0.6 + 0.4 * pose.shadow)
        ImageDraw.Draw(sh).ellipse([ax - w, cy - hh, ax + w, cy + hh], fill=int(78 * pose.shadow))
        shm = np.asarray(sh.filter(ImageFilter.GaussianBlur(0.020 * ppu))).astype(np.float32) / 255.0
        sha = shm[..., None]
        samp[..., :3] = np.array([0.22, 0.15, 0.12], np.float32) * sha + samp[..., :3] * (1 - sha)
        samp[..., 3:4] = sha + samp[..., 3:4] * (1 - sha)

    a = np.clip(samp[..., 3:4], 0, 1)
    straight = np.where(a > 1e-4, samp[..., :3] / np.maximum(a, 1e-4), 0.0)
    img = Image.fromarray((np.dstack([np.clip(straight, 0, 1), a]) * 255).astype(np.uint8), "RGBA")
    frame = premul_resize(img, (W, H))

    want = int(round(pose.stars)) if stars else 0
    if want:
        ink = np.asarray(frame)[..., 3] > 8
        spots = pick_star_spots(ink, want)
        if spots:
            big = frame.resize((fw, fh), Image.NEAREST)
            d = ImageDraw.Draw(big)
            for (sx, sy, r, rot) in spots:
                star(d, sx * SS, sy * SS, r * SS, rot + pose.star_rot, SS)
            frame = premul_resize(big, (W, H))
    return frame


# ---------------------------------------------------------------- 动作
def state_poses():
    yield "idle", [Pose() for _ in range(6)]
    yield "running", [Pose() for _ in range(6)]

    yield "waiting", [
        Pose(dy=0.020, sx=1.08, sy=0.90, flare=0.55, shadow=1.00),
        Pose(dy=-0.055, sx=0.95, sy=1.07, flare=0.85, ear_stretch=1.03, shadow=0.80),
        Pose(dy=-0.135, sx=0.99, sy=1.02, flare=-0.35, shadow=0.55),
        Pose(dy=-0.070, sx=0.97, sy=1.05, flare=-0.60, shadow=0.75),
        Pose(dy=0.030, sx=1.13, sy=0.85, flare=0.90, shadow=1.00),
        Pose(dy=0.000, sx=0.98, sy=1.03, flare=0.18, shadow=0.92),
    ]

    yield "review", [
        Pose(dy=0.030, sx=1.09, sy=0.88, flare=0.60, shadow=1.00),
        Pose(dy=-0.075, sx=0.94, sy=1.09, tilt=-3.0, flare=0.90, ear_stretch=1.04,
             shadow=0.80, stars=1, star_rot=10),
        Pose(dy=-0.180, sx=0.96, sy=1.05, tilt=2.5, flare=-0.45, shadow=0.50, stars=2, star_rot=24),
        Pose(dy=-0.120, sx=0.97, sy=1.04, tilt=1.5, flare=-0.70, shadow=0.70, stars=2, star_rot=34),
        Pose(dy=0.035, sx=1.14, sy=0.83, flare=0.95, shadow=1.00, stars=3, star_rot=8),
        Pose(dy=0.000, sx=0.99, sy=1.02, flare=0.22, shadow=0.94, stars=1, star_rot=18),
    ]

    yield "failed", [
        Pose(dy=0.015, sx=1.04, sy=0.95, tilt=4.0, flare_l=0.75, flare_r=0.35),
        Pose(dy=0.015, sx=0.97, sy=1.03, tilt=-3.4, flare_l=0.05, flare_r=0.40),
        Pose(dy=0.020, sx=1.03, sy=0.96, tilt=2.6, flare_l=0.55, flare_r=0.28),
        Pose(dy=0.015, sx=0.98, sy=1.02, tilt=-2.0, flare_l=0.14, flare_r=0.34),
        Pose(dy=0.020, sx=1.02, sy=0.97, tilt=1.5, flare_l=0.42, flare_r=0.26),
        Pose(dy=0.015, sx=0.99, sy=1.01, tilt=-1.1, flare_l=0.18, flare_r=0.30),
        Pose(dy=0.015, sx=1.01, sy=0.98, tilt=0.6, flare_l=0.34, flare_r=0.26),
        Pose(dy=0.015, sx=1.00, sy=1.00, tilt=0.0, flare_l=0.28, flare_r=0.24),
    ]

    yield "jump", [
        Pose(dy=0.020, sx=1.07, sy=0.91, flare=0.38, shadow=1.00),
        Pose(dy=-0.060, sx=0.94, sy=1.09, flare=0.75, shadow=0.80),
        Pose(dy=-0.125, sx=0.98, sy=1.03, flare=-0.38, shadow=0.58),
        Pose(dy=-0.045, sx=1.00, sy=1.00, flare=-0.16, shadow=0.84),
        Pose(dy=0.020, sx=1.06, sy=0.93, flare=0.55, shadow=1.00),
    ]

    run = []
    for i in range(8):
        ph = i % 4
        if ph == 0:
            run.append(Pose(dy=0.015, sx=1.07, sy=0.91, tilt=3.0, flare=0.55, shadow=1.00))
        elif ph == 1:
            run.append(Pose(dy=-0.050, sx=0.95, sy=1.07, tilt=5.0, flare=0.72, shadow=0.82))
        elif ph == 2:
            run.append(Pose(dy=-0.095, sx=0.99, sy=1.03, tilt=2.0, flare=-0.34, shadow=0.60))
        else:
            run.append(Pose(dy=-0.040, sx=0.98, sy=1.04, tilt=-2.0, flare=-0.55, shadow=0.80))
    yield "run_r", run


ROWS = [("idle", 0), ("run_r", 1), ("run_l", 2), (None, 3), ("jump", 4),
        ("failed", 5), ("waiting", 6), ("running", 7), ("review", 8)]


def build(unit, SS, stars=True):
    return {state: [render(p, unit, SS, stars) for p in poses] for state, poses in state_poses()}


def worst_margin(frames):
    worst = (W, H)
    for fl in frames.values():
        for fr in fl:
            m = margins(fr)
            worst = (min(worst[0], min(m[:2])), min(worst[1], min(m[2:])))
    return worst


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    build_dir = os.path.join(root, "build")
    os.makedirs(build_dir, exist_ok=True)

    chosen = None
    for unit in range(120, 56, -2):
        worst = worst_margin(build(unit, 1, stars=False))
        print(f"unit={unit}px(球宽) 最差边距={worst}" + ("  ✅" if min(worst) >= SAFE else ""))
        if min(worst) >= SAFE:
            chosen = unit
            break
    assert chosen, "找不到不溢出的尺寸"
    SS = max(2, min(4, int(round(WB / chosen))))
    print("采用 unit=%d，SS=%d（源/目标缩放 %.2fx）" % (chosen, SS, WB / (chosen * SS)))
    frames = build(chosen, SS, stars=True)
    worst = worst_margin(frames)
    print("正式图集最差边距(左右,上下):", worst)
    assert min(worst) >= SAFE - 1

    sheet = Image.new("RGBA", (W * 8, H * 9), (0, 0, 0, 0))
    for state, row in ROWS:
        if state is None:
            continue
        fl = ([f.transpose(Image.FLIP_LEFT_RIGHT) for f in frames["run_r"]]
              if state == "run_l" else frames[state])
        for col, fr in enumerate(fl[:8]):
            sheet.paste(fr, (col * W, row * H))
    sheet_path = os.path.join(build_dir, "spritesheet.png")
    sheet.save(sheet_path, optimize=True)
    print("sheet", sheet.size, os.path.getsize(sheet_path), "bytes")

    pet_json = {
        "name": "橙色小包裹",
        "displayName": "橙色小包裹",
        "title": "橙色小包裹",
        "description": "斧乃木余接头顶的橙色小包裹（原画抠图，保留明暗）：待机与运行中完全静止；需要你处理或任务完成待验收时才跳动并冒出星星。",
        "spritesheetPath": "spritesheet.png",
    }
    json_path = os.path.join(build_dir, "pet.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(pet_json, f, ensure_ascii=False, indent=2)
    zip_path = os.path.join(root, "yotsugi-bundle.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(json_path, "pet.json")
        z.write(sheet_path, "spritesheet.png")
    print("zip", zip_path, os.path.getsize(zip_path), "bytes sha256",
          hashlib.sha256(open(zip_path, "rb").read()).hexdigest()[:16])

    bgc = (243, 243, 241, 255)
    plan = [("idle", 2, 220), ("waiting", 2, 145), ("review", 2, 145), ("failed", 1, 145), ("jump", 2, 120)]
    gif, dur = [], []
    for state, loops, ms in plan:
        for _ in range(loops):
            for fr in frames[state]:
                bg = Image.new("RGBA", (W, H), bgc)
                bg.alpha_composite(fr)
                gif.append(bg.convert("RGB").resize((W * 2, H * 2), Image.LANCZOS))
                dur.append(ms)
    gif[0].save(os.path.join(root, "preview.gif"), save_all=True, append_images=gif[1:],
                duration=dur, loop=0, disposal=2)

    tiles = []
    for state in ("idle", "waiting", "review"):
        for fr in frames[state]:
            bg = Image.new("RGBA", (W, H), bgc)
            bg.alpha_composite(fr)
            tiles.append(bg.convert("RGB").resize((W * 2, H * 2), Image.LANCZOS))
    strip = Image.new("RGB", (W * 2 * 6, H * 2 * 3), (255, 255, 255))
    for i, t in enumerate(tiles):
        strip.paste(t, ((i % 6) * W * 2, (i // 6) * H * 2))
    strip.save(os.path.join(root, "preview_strip.png"))

    idle_big = Image.new("RGBA", (W, H), bgc)
    idle_big.alpha_composite(frames["idle"][0])
    idle_big.convert("RGB").resize((W * 4, H * 4), Image.LANCZOS).save(os.path.join(root, "preview_idle.png"))
    print("previews saved")


if __name__ == "__main__":
    main()
