#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
draw_pet.py -- 用 numpy + PIL 纯手绘 "橙色小包裹"（斧乃木余接头顶的橙色兔子布包/帽子）.

不抠图、不使用参考图像素，全部由程序化几何 + 明暗场绘制。
第 2 轮美术调整：加粗深棕红描边、加强对比度、不对称耳朵（左短右长 + 左耳尖外翻折面）、
软布结 + 两条布尾、眉褶线、cel 核心阴影、更亮的眼睛与高光点。

输出:
    <drawn>/creature_drawn.png          RGBA 透明背景最终图 (1000x900)
    <drawn>/creature_drawn_preview.jpg  三底预览 + 190px 真实尺度 + 局部放大
    <drawn>/creature_drawn_big.jpg      浅灰底大图 (裁到内容 + 约 20px 边距, 约 900px 宽)

依赖: python3, numpy, Pillow  (无 scipy / cairo)
用法: python3 draw_pet.py      (PET_SS=4 可调超采样倍率)
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# ----------------------------------------------------------------------------- 基础
FW, FH = 1000, 900          # 输出尺寸
SS = int(os.environ.get("PET_SS", "4"))   # 超采样倍率 (渲染 4000x3600 -> 缩到 1000x900)
CW, CH = FW * SS, FH * SS

DRAWN_DIR = "/home/wyatt/workspace/pet-bundle/drawn"
SCRATCH = "/home/wyatt/.pi-desktop/scratch/4fe175ee-df33-44f8-b710-e36b905f2c1a/pet_drawn"

def hx(h):
    h = h.lstrip('#')
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0

# ------------------------------------------------------------------- 调色板 (对比 hat1/hat2 实测后加强对比)
PAL = dict(
    body_lit    = hx('#F9AF7F'),   # 受光面
    body_mid    = hx('#EE9A66'),   # 主体 midtone (hat1 实测 #EA9964)
    body_warm   = hx('#E68E5A'),
    shadow_soft = hx('#D06E40'),
    shadow_mid  = hx('#BB5230'),
    shadow_deep = hx('#AC3F20'),   # 核心阴影 (比上一版更深更红)
    shadow_core = hx('#9C351A'),
    bounce      = hx('#D2703F'),   # 底部反光
    rim_cream   = hx('#FFDFAF'),
    rim_bright  = hx('#FFF8EC'),
    ear_mid     = hx('#EE9A66'),
    ear_lit     = hx('#FBB885'),
    ear_hi      = hx('#FFE3B9'),
    ear_hi2     = hx('#FFFAF0'),
    ear_inner   = hx('#C4683F'),   # 耳朵内侧折面
    ear_dark    = hx('#C0592F'),
    ear_deep    = hx('#AB4421'),
    ear_crease  = hx('#6E2F15'),
    eye_white   = hx('#FDFEFF'),
    eye_shade   = hx('#CBD9F2'),
    eye_shade2  = hx('#BDCDF0'),
    eye_line    = hx('#4E2111'),
    pupil       = hx('#1F0A05'),
    pupil_top   = hx('#361610'),
    outline     = hx('#55250F'),   # 深棕红描边 (hat1 实测 #562A1B)
    knot_lit    = hx('#FAB385'),
    knot_mid    = hx('#EE9A66'),
    knot_dark   = hx('#BC5632'),
    knot_deep   = hx('#A4431F'),
)

# ----------------------------------------------------------------------------- 工具
LIGHT2 = np.array([-0.62, -0.785], np.float32)     # 指向光源的 2D 方向 (左上)
LIGHT2 /= np.linalg.norm(LIGHT2)
SH = -LIGHT2                                       # 背光方向 (右下)

OL_BALL = 6.1     # 球体描边基准宽度 (球宽 469 的 1.3%)
OL_EAR  = 5.3
OL_EYE  = 4.5

def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)

def lerp_stops(t, stops):
    pos = [s[0] for s in stops]
    cols = np.array([s[1] for s in stops], np.float32)
    out = np.empty(np.shape(t) + (3,), np.float32)
    for c in range(3):
        out[..., c] = np.interp(t, pos, cols[:, c]).astype(np.float32)
    return out

def stop_fn(stops, t):
    s = np.asarray(stops, np.float64)
    return np.interp(t, s[:, 0], s[:, 1])

def poly_img(pts):
    im = Image.new('L', (CW, CH), 0)
    ImageDraw.Draw(im).polygon([(float(x) * SS, float(y) * SS) for x, y in pts], fill=255)
    return im

def poly_mask(pts):
    return np.asarray(poly_img(pts), np.float32) / 255.0

def stroke_var_mask(pts, widths, closed=True):
    """可变粗细描边：逐段直线 + 端点圆，转折处自然变粗、无自交洞。"""
    im = Image.new('L', (CW, CH), 0)
    d = ImageDraw.Draw(im)
    P = [(float(x) * SS, float(y) * SS) for x, y in pts]
    W = [float(w) * SS for w in widths]
    if closed:
        P = P + [P[0]]
        W = W + [W[0]]
    for i in range(len(P) - 1):
        w = max(1, int(round(0.5 * (W[i] + W[i + 1]))))
        d.line([P[i], P[i + 1]], fill=255, width=w)
        r = w / 2.0
        d.ellipse([P[i][0] - r, P[i][1] - r, P[i][0] + r, P[i][1] + r], fill=255)
    r = max(1.0, W[-1] / 2.0)
    d.ellipse([P[-1][0] - r, P[-1][1] - r, P[-1][0] + r, P[-1][1] + r], fill=255)
    return np.asarray(im, np.float32) / 255.0

def stroke_mask(pts, width, closed=True):
    return stroke_var_mask(pts, [width] * len(pts), closed=closed)

def blur_mask(m, r):
    im = Image.fromarray(np.clip(m * 255.0, 0, 255).astype(np.uint8), 'L')
    im = im.filter(ImageFilter.GaussianBlur(r * SS))
    return np.asarray(im, np.float32) / 255.0

def tapered_stroke(pts, w0, w1):
    """沿折线生成粗细渐变的封闭多边形（布褶/折痕线）"""
    P = np.asarray(pts, np.float64)
    n = len(P)
    tg = np.gradient(P, axis=0)
    ln = np.maximum(np.hypot(tg[:, 0], tg[:, 1]), 1e-6)
    nx = tg[:, 1] / ln
    ny = -tg[:, 0] / ln
    ws = np.linspace(w0, w1, n) * 0.5
    a = np.stack([P[:, 0] + nx * ws, P[:, 1] + ny * ws], 1)
    b = np.stack([P[:, 0] - nx * ws, P[:, 1] - ny * ws], 1)
    return np.concatenate([a, b[::-1]], 0)

def taper_mask(pts, w0, w1):
    return poly_mask(tapered_stroke(pts, w0, w1))

# --------------------------------------------------------------- 画布 (预乘 alpha)
IMG = np.zeros((CH, CW, 3), np.float32)
ALP = np.zeros((CH, CW), np.float32)

xs = (np.arange(CW, dtype=np.float32) + 0.5) / SS
ys = (np.arange(CH, dtype=np.float32) + 0.5) / SS
PX = np.broadcast_to(xs[None, :], (CH, CW))
PY = np.broadcast_to(ys[:, None], (CH, CW))

def over(color, m):
    """source-over 合成 (预乘): color (3,) 或 (h,w,3), m (h,w) 覆盖率"""
    global IMG, ALP
    m = np.clip(m, 0.0, 1.0)
    c = color if np.ndim(color) == 3 else color.reshape(1, 1, 3)
    inv = 1.0 - m
    IMG *= inv[..., None]
    IMG += c * m[..., None]
    ALP *= inv
    ALP += m

# ----------------------------------------------------------------------- 形状工具
def rot_pts(pts, ang_deg, cx=0.0, cy=0.0):
    a = np.deg2rad(ang_deg)
    ca, sa = np.cos(a), np.sin(a)
    p = np.asarray(pts, np.float64) - np.array([cx, cy])
    x = p[:, 0] * ca - p[:, 1] * sa
    y = p[:, 0] * sa + p[:, 1] * ca
    return np.stack([x + cx, y + cy], 1)

def ellipse_pts(cx, cy, rx, ry, rot=0.0, n=200, p=2.0):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    c, s = np.cos(t), np.sin(t)
    if p != 2.0:
        k = 2.0 / p
        c = np.sign(c) * np.abs(c) ** k
        s = np.sign(s) * np.abs(s) ** k
    pts = np.stack([cx + rx * c, cy + ry * s], 1)
    if rot:
        pts = rot_pts(pts, rot, cx, cy)
    return pts

def cr_curve(ctrl, per_seg=90, closed=False):
    """Catmull-Rom 样条 -> 折线"""
    P = np.asarray(ctrl, np.float64)
    n = len(P)
    ts = np.linspace(0.0, 1.0, per_seg, endpoint=False)[:, None]
    out = []
    if closed:
        for i in range(n):
            p0, p1, p2, p3 = P[(i - 1) % n], P[i], P[(i + 1) % n], P[(i + 2) % n]
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * ts
                              + (2 * p0 - 5 * p1 + 4 * p2 - p3) * ts ** 2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * ts ** 3))
    else:
        Q = np.vstack([P[0] + (P[0] - P[1]), P, P[-1] + (P[-1] - P[-2])])
        for i in range(n - 1):
            p0, p1, p2, p3 = Q[i], Q[i + 1], Q[i + 2], Q[i + 3]
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * ts
                              + (2 * p0 - 5 * p1 + 4 * p2 - p3) * ts ** 2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * ts ** 3))
        out.append(P[-1][None, :])
    return np.vstack(out)

def resample(C, n):
    """按弧长重采样到 n 点"""
    d = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(C[:, 0]), np.diff(C[:, 1])))])
    s = np.linspace(0.0, d[-1], n)
    return np.stack([np.interp(s, d, C[:, 0]), np.interp(s, d, C[:, 1])], 1)

def frames_open(C, n0=None):
    """切线 + 连续法线 (法线在基点朝 LIGHT2 一侧, 之后沿用连续性)"""
    T = np.gradient(C, axis=0)
    L = np.maximum(np.hypot(T[:, 0], T[:, 1]), 1e-6)
    T = T / L[:, None]
    N = np.stack([T[:, 1], -T[:, 0]], 1)
    s0 = 1.0 if (N[0] @ LIGHT2) >= 0 else -1.0
    if n0 is not None:
        s0 = n0
    out = np.empty_like(N)
    out[0] = N[0] * s0
    for i in range(1, len(N)):
        out[i] = N[i] if (N[i] @ out[i - 1]) >= 0 else -N[i]
    return T, out

def frames_closed(C):
    """闭合曲线切线 + 指向内侧的法线"""
    T = np.gradient(np.vstack([C, C[:1]]), axis=0)[:len(C)]
    L = np.maximum(np.hypot(T[:, 0], T[:, 1]), 1e-6)
    T = T / L[:, None]
    N = np.stack([T[:, 1], -T[:, 0]], 1)
    c = C.mean(0)
    if ((c - C[0]) @ N[0]) < 0:
        N = -N
    return T, N

# ============================================================================= 1. 耳朵
def ear_render(sp, flip=None):
    """
    sp: ctrl (中心线控制点) / whi / wdn (半宽 stops) / ow (描边基准)
    flip: dict(t0, ...) 耳尖外翻：翻转高光边 + 内侧折面
    """
    C = resample(cr_curve(sp['ctrl'], per_seg=110), 520)
    T, N = frames_open(C)
    n = len(C)
    t = np.linspace(0.0, 1.0, n)
    wh = stop_fn(sp['whi'], t)
    wd = stop_fn(sp['wdn'], t)
    p_hi = C + N * wh[:, None]
    p_dn = C - N * wd[:, None]
    body = np.concatenate([p_hi, p_dn[::-1]], 0)
    m_body = poly_mask(body)

    # ---- 底色：沿长度方向渐变 (靠结一端偏暗暖)
    base = C[0]
    u = (C[-1] - base)
    L = np.hypot(*u)
    u = u / L
    tpx = np.clip(((PX - base[0]) * u[0] + (PY - base[1]) * u[1]) / L, 0.0, 1.0)
    over(lerp_stops(tpx, [
        (0.00, hx('#DE8757')),
        (0.16, hx('#E99463')),
        (0.45, PAL['ear_mid']),
        (0.80, hx('#F0A070')),
        (1.00, hx('#F3A576')),
    ]), m_body)

    # ---- 侧带工具：hi 侧从受光边缘向内 fr*whi，dn 侧从背光边缘向内 fr*wdn
    def band_hi(fr):
        inner = C + N * (wh * (1.0 - fr))[:, None]
        return np.concatenate([p_hi, inner[::-1]], 0)

    def band_dn(fr):
        inner = C - N * (wd * (1.0 - fr))[:, None]
        return np.concatenate([inner, p_dn[::-1]], 0)

    # ---- cel 背光带 (远离光源一侧), 两端收细
    f1 = 0.44 * smoothstep(0.015, 0.20, t) * (1.0 - smoothstep(0.86, 1.0, t))
    over(hx('#C25C33'), poly_mask(band_dn(f1)) * m_body * 0.97)
    f2 = 0.13 * smoothstep(0.03, 0.22, t) * (1.0 - smoothstep(0.82, 1.0, t))
    over(hx('#A8421F'), poly_mask(band_dn(f2)) * m_body * 0.80)

    # ---- 靠结的环境遮蔽
    over(PAL['ear_deep'], m_body * (0.42 * smoothstep(0.20, 0.0, tpx)))

    # ---- 折面楔形 (中段背光侧加宽, 表现布面折叠/翻卷的内侧)
    if sp.get('inner', True):
        g0, g1 = 0.42, 0.84
        wedge = 0.42 * np.clip(np.sin(np.pi * np.clip((t - g0) / (g1 - g0), 0.0, 1.0)), 0.0, 1.0) ** 0.85
        over(hx('#BC5430'), poly_mask(band_dn(np.minimum(f1 + wedge, 0.92))) * m_body * 0.95)

    # ---- 纵向折痕线 (从结附近起, 沿耳长 1/3 处, 逐渐变细)
    off = 0.30 * wd * (t ** 0.45)
    cr = C - N * off[:, None]
    i0, i1 = 26, 420
    over(PAL['ear_crease'], taper_mask(cr[i0:i1], 6.6, 1.2) * m_body * 0.88)

    # ---- 耳尖外翻 (左耳): 尖段压成内侧暗面, 高光边换到另一侧
    if flip:
        t0 = flip['t0']
        sel = t >= t0
        if sel.sum() > 6:
            Cs, Ns = C[sel], N[sel]
            wsi = (wh[sel], wd[sel])
            tip = np.concatenate([p_hi[sel], p_dn[sel][::-1]], 0)
            m_tip = poly_mask(tip) * m_body
            over(PAL['ear_inner'], m_tip * 0.82)
            # 折线 (横跨耳朵宽度的折痕)
            k = int(np.argmin(np.abs(t - t0)))
            fold = np.stack([C[k] + N[k] * wh[k], C[k] - N[k] * wd[k]], 0)
            fold = cr_curve(fold, per_seg=40)
            over(PAL['ear_crease'], taper_mask(fold, 6.5, 6.5) * m_body * 0.95)
            # 翻卷后的受光边 (落在原背光侧)
            hb = np.concatenate([p_dn[sel], (Cs - Ns * (wsi[1] * 0.36)[:, None])[::-1]], 0)
            over(PAL['ear_hi'], poly_mask(hb) * m_tip * 0.95)
            hb2 = np.concatenate([p_dn[sel], (Cs - Ns * (wsi[1] * 0.15)[:, None])[::-1]], 0)
            over(PAL['ear_hi2'], poly_mask(hb2) * m_tip * 0.95)

    # ---- 受光边奶油色高光带 (外侧)
    if not flip:
        g1 = 0.30 * smoothstep(0.05, 0.30, t) * (1.0 - smoothstep(0.92, 1.0, t))
        over(lerp_stops(tpx, [(0.0, PAL['ear_hi']), (0.5, PAL['ear_hi']), (1.0, PAL['ear_hi2'])]),
             poly_mask(band_hi(g1)) * m_body * 0.95)
        g2 = 0.13 * smoothstep(0.08, 0.34, t) * (1.0 - smoothstep(0.90, 1.0, t))
        over(PAL['ear_hi2'], poly_mask(band_hi(g2)) * m_body * 0.95)
    else:
        t0 = flip['t0']
        g1 = 0.30 * smoothstep(0.05, 0.30, t) * (1.0 - smoothstep(t0 - 0.16, t0 - 0.01, t))
        over(PAL['ear_hi'], poly_mask(band_hi(g1)) * m_body * 0.95)
        g2 = 0.13 * smoothstep(0.08, 0.34, t) * (1.0 - smoothstep(t0 - 0.20, t0 - 0.03, t))
        over(PAL['ear_hi2'], poly_mask(band_hi(g2)) * m_body * 0.95)

    # ---- 描边 (粗细随耳朵宽度变化)
    wp = (wh + wd) / max(float((wh + wd).max()), 1e-6)
    ow = sp.get('ow', OL_EAR) * (0.42 + 0.58 * wp ** 0.70)
    op = np.concatenate([p_hi, p_dn[::-1]], 0)
    owp = np.concatenate([ow, ow[::-1]], 0)
    step = max(1, len(op) // 300)
    over(PAL['outline'], stroke_var_mask(op[::step], owp[::step], closed=True))

# ============================================================================= 2. 球体
BCX, BCY = 500.0, 690.0
BRX, BRY = 246.0, 176.0
BALL_P = 2.32

def ball_rr(th):
    r = (1.0
         + 0.056 * np.cos(th - 2.36)
         + 0.040 * np.cos(2 * th - 1.06)
         - 0.024 * np.cos(3 * th - 0.42)
         + 0.013 * np.cos(4 * th + 0.95))
    return r / 1.10

def ball_outline_pts(n=520):
    th = np.linspace(-np.pi, np.pi, n, endpoint=False)
    G = (np.abs(np.cos(th)) ** BALL_P + np.abs(np.sin(th)) ** BALL_P) ** (1.0 / BALL_P)
    r = ball_rr(th) / G
    return np.stack([BCX + BRX * r * np.cos(th), BCY + BRY * r * np.sin(th)], 1)

def draw_ball():
    X = (PX - BCX) / BRX
    Y = (PY - BCY) / BRY
    th = np.arctan2(Y, X)                       # 0=右, +pi/2=下
    Rp = (np.abs(X) ** BALL_P + np.abs(Y) ** BALL_P) ** (1.0 / BALL_P)
    F = Rp / ball_rr(th)
    m_ball = (F < 1.0).astype(np.float32)

    # ---- 底色：左上亮 -> 右下稍暖 (整体略提饱和)
    g = X * SH[0] + Y * SH[1]
    t = np.clip((g + 1.05) / 2.10, 0.0, 1.0)
    over(lerp_stops(t, [
        (0.00, PAL['body_lit']),
        (0.30, hx('#F2A170')),
        (0.62, PAL['body_mid']),
        (1.00, PAL['body_warm']),
    ]), m_ball)

    # 顶部受光块 (布料朝上的面更亮)
    over(hx('#FFBB8E'), m_ball * (0.20 * smoothstep(0.30, -0.95, Y)))

    # ---- cel 核心阴影：沿球体右下边缘贴合的月牙 (硬边)
    th_dark = 0.80                              # 最暗方向 (右下)
    d = (th - th_dark + np.pi) % (2 * np.pi) - np.pi
    thick = 0.33 * np.exp(-(d / 1.22) ** 2) + 0.045 * np.exp(-(d / 2.6) ** 2)
    edge = 1.0 - thick
    m_sh = m_ball * smoothstep(edge - 0.014, edge + 0.010, F)
    over(lerp_stops(np.clip(thick / 0.34, 0, 1), [(0.0, hx('#CB6A3C')), (0.45, PAL['shadow_mid']),
                                                   (1.0, PAL['shadow_deep'])]), m_sh * 0.98)
    # 阴影内侧再压一层 (更深的核心)
    thick2 = 0.155 * np.exp(-(d / 1.00) ** 2)
    edge2 = 1.0 - thick2
    over(PAL['shadow_core'], m_ball * smoothstep(edge2 - 0.020, edge2 + 0.008, F) * 0.80)

    # 阴影内极边缘一条更深的收边
    over(hx('#8E2F14'), m_ball * smoothstep(0.955, 0.998, F) * smoothstep(-0.6, 0.5, d) * 0.55)

    # ---- 底部反光 (hat2): 阴影底部的一条暖亮带
    over(PAL['bounce'], m_ball * smoothstep(0.80, 0.99, F) * smoothstep(0.55, 1.45, d)
         * smoothstep(-0.2, 0.6, Y) * 0.42)

    # ---- 受光侧柔和体积光
    over(hx('#FFC79A'), m_ball * (0.16 * np.clip(-g, 0.0, 1.0) ** 1.6))

    # ---- 边缘光 (左上/顶部 奶油色带) — 更亮更干净
    thL = np.arctan2(LIGHT2[1], LIGHT2[0])      # 左上
    dth = np.abs((th - thL + np.pi) % (2 * np.pi) - np.pi)
    angw = smoothstep(1.48, 0.10, dth)
    over(hx('#FFE0B0'), m_ball * (angw * smoothstep(0.840, 0.905, F)) * 0.97)
    over(hx('#FFF4E0'), m_ball * (angw * smoothstep(0.925, 0.972, F)) * 0.96)
    over(PAL['rim_bright'], m_ball * (angw * smoothstep(0.975, 1.002, F)) * 0.95)

    # ---- 眉褶棱线 (眼睛上方的布褶) : 亮脊 + 暗线
    brow = cr_curve([(318, 630), (396, 590), (486, 568), (588, 562), (678, 574), (734, 600)], per_seg=40)
    over(PAL['rim_cream'], taper_mask(brow - np.array([0.0, 8.0]), 2.0, 8.0) * m_ball * 0.46)
    over(hx('#AE4826'), taper_mask(brow, 1.6, 6.4) * m_ball * 0.80)
    brow2 = cr_curve([(352, 660), (410, 630), (470, 618)], per_seg=24)
    over(hx('#B8532E'), taper_mask(brow2, 1.2, 4.0) * m_ball * 0.50)

    # ---- 结下方投影
    dsh = np.hypot((PX - 516.0) / 104.0, (PY - 560.0) / 32.0)
    over(hx('#C05A32'), m_ball * (0.34 * smoothstep(1.05, 0.25, dsh)))

    # ---- 左上小高光点 (hat2 的圆点 + hat1 的椭圆高光)
    ang = np.deg2rad(-42.0)
    hx0, hy0 = 332.0, 648.0
    ux = (PX - hx0) * np.cos(ang) + (PY - hy0) * np.sin(ang)
    uy = -(PX - hx0) * np.sin(ang) + (PY - hy0) * np.cos(ang)
    sp1 = smoothstep(1.0, 0.55, np.hypot(ux / 20.0, uy / 10.0))
    over(PAL['rim_bright'], m_ball * sp1 * 0.78)
    d2 = np.hypot(PX - 300.0, PY - 706.0)
    over(hx('#FFEBD1'), m_ball * smoothstep(12.0, 5.5, d2) * 0.45)

    return m_ball

def draw_ball_outline():
    pts = ball_outline_pts(420)
    # 下缘略粗 (hat1 下缘描边更实), 上缘略细
    th = np.arctan2(pts[:, 1] - BCY, pts[:, 0] - BCX)
    w = OL_BALL * (0.86 + 0.30 * np.clip(np.sin(th), 0, 1) ** 1.4
                   + 0.10 * np.clip(-np.cos(th), 0, 1))
    over(PAL['outline'], stroke_var_mask(pts, w, closed=True))

# ============================================================================= 3. 眼睛
def draw_eye(cx, cy, rx, ry, rot, pcx, pcy, prx, pry):
    poly = ellipse_pts(cx, cy, rx, ry, rot=rot, n=260)
    m_eye = poly_mask(poly)

    # 眼白：更白 + 底部冷灰蓝阴影
    ny = np.clip((PY - (cy - ry)) / (2.0 * ry), 0.0, 1.0)
    over(lerp_stops(ny, [
        (0.00, PAL['eye_white']),
        (0.50, hx('#F7FAFF')),
        (1.00, hx('#E2EAF9')),
    ]), m_eye)
    over(PAL['eye_shade'], m_eye * (0.55 * smoothstep(0.52, 0.86, ny)))
    over(PAL['eye_shade2'], m_eye * (0.45 * smoothstep(0.86, 1.02, ny)))
    # 左上一点提亮
    over(hx('#FFFFFF'), m_eye * (0.55 * smoothstep(0.55, 0.05, np.hypot((PX - (cx - rx * 0.35)) / (rx * 0.72),
                                                                     (PY - (cy - ry * 0.45)) / (ry * 0.62)))))

    # 瞳孔 (被眼眶裁切)
    m_pup = poly_mask(ellipse_pts(pcx, pcy, prx, pry, rot=rot * 0.4, n=200)) * m_eye
    pyy = np.clip((PY - (pcy - pry)) / (2.0 * pry), 0.0, 1.0)
    over(lerp_stops(pyy, [(0.0, PAL['pupil_top']), (0.55, PAL['pupil']), (1.0, hx('#150603'))]), m_pup)

    # 眼眶描边 (下缘略粗)
    op = resample(np.vstack([poly, poly[:1]]), 220)
    th = np.arctan2(op[:, 1] - cy, op[:, 0] - cx)
    w = OL_EYE * (0.92 + 0.34 * np.clip(np.sin(th), 0, 1) ** 1.3)
    over(PAL['eye_line'], stroke_var_mask(op, w, closed=True))

# ============================================================================= 4. 结 / 带子 / 布尾
KX, KY = 498.0, 520.0
KNOT_CTRL = [(-49, 20), (-53, -5), (-31, -30), (0, -35), (31, -29), (49, -4),
             (45, 22), (22, 37), (-14, 39)]

def draw_strip(ctrl, wh, wd, col_stops, notch=0.30, notch0=0.0, ow=4.8, cap=True):
    """软布条：中心线 + 半宽 stops，末端可带燕尾缺口"""
    C = resample(cr_curve(ctrl, per_seg=50), 150)
    T, N = frames_open(C)
    n = len(C)
    t = np.linspace(0, 1, n)
    wha = stop_fn(wh, t)
    wda = stop_fn(wd, t)
    p_hi = C + N * wha[:, None]
    p_dn = C - N * wda[:, None]
    notch_edges = []
    pts = np.concatenate([p_hi, p_dn[::-1]], 0)
    if notch > 0 and cap:
        apex_e = C[-1] - T[-1] * (notch * (wha[-1] + wda[-1]))
        pts = np.concatenate([p_hi, [apex_e], p_dn[::-1]], 0)
        notch_edges.append(np.stack([p_hi[-1], apex_e, p_dn[-1]], 0))
    if notch0 > 0:
        apex_s = C[0] + T[0] * (notch0 * (wha[0] + wda[0]))
        pts = np.concatenate([[apex_s], pts], 0)
        notch_edges.append(np.stack([p_dn[0], apex_s, p_hi[0]], 0))
    m = poly_mask(pts)

    # 底色 (沿条带长度)
    base = C[0]
    u = (C[-1] - base)
    L = max(float(np.hypot(*u)), 1e-6)
    u = u / L
    tpx = np.clip(((PX - base[0]) * u[0] + (PY - base[1]) * u[1]) / L, 0, 1)
    over(lerp_stops(tpx, col_stops), m)

    def band_hi(fr):
        inner = C + N * (wha * (1.0 - fr))[:, None]
        return np.concatenate([p_hi, inner[::-1]], 0)

    def band_dn(fr):
        inner = C - N * (wda * (1.0 - fr))[:, None]
        return np.concatenate([inner, p_dn[::-1]], 0)
    # 暗侧 (下缘)
    f1 = 0.42 * smoothstep(0.02, 0.22, t) * (1.0 - smoothstep(0.86, 1.0, t))
    over(hx('#C05A31'), poly_mask(band_dn(f1)) * m * 0.80)
    # 亮边 (上缘)
    g1 = 0.30 * smoothstep(0.05, 0.30, t) * (1.0 - smoothstep(0.80, 1.0, t))
    over(PAL['ear_hi'], poly_mask(band_hi(g1)) * m * 0.92)
    # 描边
    over(PAL['outline'], stroke_var_mask(pts, [ow] * len(pts), closed=True))
    # 缺口边缘描边
    for ne in notch_edges:
        over(PAL['outline'], stroke_var_mask(ne, [ow * 0.95] * 3, closed=False))

def draw_knot():
    C = resample(cr_curve([(KX + x, KY + y) for x, y in KNOT_CTRL], per_seg=60, closed=True), 300)
    m = poly_mask(C)
    dx = (PX - KX)
    dy = (PY - KY)
    a = np.deg2rad(-12.0)
    X = (dx * np.cos(a) + dy * np.sin(a)) / 54.0
    Y = (-dx * np.sin(a) + dy * np.cos(a)) / 40.0

    # 底色
    over(lerp_stops(np.clip((X * SH[0] + Y * SH[1] + 1.0) / 2.0, 0, 1),
                    [(0.0, PAL['knot_dark']), (0.45, PAL['knot_mid']), (1.0, PAL['knot_lit'])]), m)
    # 受光面 (左半，硬边 cel)
    over(PAL['knot_lit'], m * smoothstep(-0.10, -0.34, X) * 0.85)
    # 背光面 (右下，硬边 cel)
    over(PAL['knot_dark'], m * smoothstep(0.10, 0.42, X + 0.35 * Y) * 0.92)
    over(PAL['knot_deep'], m * smoothstep(0.55, 0.95, X + 0.5 * Y) * 0.75)

    # 布结的折缝 (斜向)
    fold = cr_curve([(KX - 2, KY - 39), (KX + 6, KY - 14), (KX + 2, KY + 12), (KX + 10, KY + 38)], per_seg=30)
    over(PAL['ear_crease'], taper_mask(fold, 7.2, 4.2) * m * 0.85)
    over(PAL['rim_cream'], taper_mask(fold - np.array([7.0, 0.0]), 1.5, 3.5) * m * 0.55)
    over(PAL['rim_cream'], taper_mask(fold - np.array([7.0, 0.0]), 1.5, 3.5) * m * 0.55)
    fold2 = cr_curve([(KX - 33, KY - 20), (KX - 24, KY + 2), (KX - 30, KY + 22)], per_seg=20)
    over(PAL['ear_crease'], taper_mask(fold2, 5.4, 2.6) * m * 0.62)
    fold3 = cr_curve([(KX + 24, KY - 26), (KX + 30, KY - 4), (KX + 26, KY + 20)], per_seg=20)
    over(PAL['knot_deep'], taper_mask(fold3, 5.4, 2.6) * m * 0.55)
    # 左上高光
    over(PAL['ear_hi2'], m * smoothstep(0.24, 0.86, -Y) * smoothstep(0.20, -0.75, X) * 0.80)

    # 描边
    op = resample(np.vstack([C, C[:1]]), 200)
    th = np.arctan2(op[:, 1] - KY, op[:, 0] - KX)
    w = 5.6 * (0.88 + 0.26 * np.clip(np.cos(th + 0.6), 0, 1))
    over(PAL['outline'], stroke_var_mask(op, w, closed=True))

# ============================================================================= 主流程
EAR_R = dict(
    ctrl=[(518, 528), (582, 420), (656, 306), (752, 200), (856, 104), (950, 34)],
    whi=[(0, 20), (0.10, 44), (0.28, 68), (0.48, 80), (0.68, 68), (0.86, 36), (1.0, 0)],
    wdn=[(0, 24), (0.10, 50), (0.28, 70), (0.48, 72), (0.68, 60), (0.86, 30), (1.0, 0)],
)
EAR_L = dict(
    ctrl=[(476, 526), (408, 546), (344, 546), (286, 516), (236, 470), (194, 412), (156, 348), (94, 262)],
    whi=[(0, 18), (0.12, 34), (0.26, 32), (0.42, 52), (0.58, 62), (0.72, 60), (0.84, 46), (0.92, 30), (0.97, 13), (1.0, 0)],
    wdn=[(0, 22), (0.12, 38), (0.26, 34), (0.42, 54), (0.58, 66), (0.72, 62), (0.84, 46), (0.92, 28), (0.97, 11), (1.0, 0)],
)

EYES = [
    # cx,  cy,  rx,  ry,  rot, pcx, pcy, prx, pry
    (430.0, 658.0, 50.0, 57.0,  6.0, 422.0, 673.0, 26.0, 28.5),   # 左眼：略小略低，瞳孔偏左下
    (584.0, 642.0, 55.0, 60.0, -5.0, 593.0, 627.0, 29.0, 31.0),   # 右眼：略大略高，瞳孔偏右上
]

def render():
    draw_ball()
    draw_ball_outline()
    # 耳朵在球体之上（耳根压在球顶，与原作一致）
    ear_render(EAR_R)
    ear_render(EAR_L)
    for e in EYES:
        draw_eye(*e)
    # 绕在球顶的布带，两端是燕尾布尾
    draw_strip([(330, 592), (382, 556), (448, 534), (522, 528), (592, 538), (650, 566), (676, 600)],
               [(0, 20), (0.25, 23), (0.5, 24), (0.75, 23), (1.0, 19)],
               [(0, 21), (0.25, 24), (0.5, 25), (0.75, 24), (1.0, 20)],
               [(0.0, hx('#DA8250')), (0.45, hx('#EC9765')), (1.0, hx('#EDA074'))],
               notch=0.45, notch0=0.45, ow=4.8)
    draw_knot()

# ============================================================================= 输出
def downsample():
    rgb_im = Image.fromarray(np.clip(IMG * 255.0, 0, 255).astype(np.uint8), 'RGB')
    a_im = Image.fromarray(np.clip(ALP * 255.0, 0, 255).astype(np.uint8), 'L')
    rgb_s = np.asarray(rgb_im.resize((FW, FH), Image.LANCZOS), np.float32) / 255.0
    a_s = np.clip(np.asarray(a_im.resize((FW, FH), Image.LANCZOS), np.float32) / 255.0, 0.0, 1.0)
    rgb_s = np.clip(rgb_s / np.maximum(a_s, 1e-4)[..., None], 0.0, 1.0)
    out = np.dstack([rgb_s, a_s])
    return Image.fromarray(np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8), 'RGBA')

# ------------------------------------------------------------------ 预览图 (自检 + 交付)
def _checker(w, h, s=16, c1=(234, 234, 234), c2=(198, 198, 198)):
    yy, xx = np.mgrid[0:h, 0:w]
    m = ((xx // s + yy // s) % 2).astype(bool)
    return np.where(m[..., None], np.array(c2, np.float32), np.array(c1, np.float32)) / 255.0

def _comp(im, bg):
    a = np.asarray(im, np.float32) / 255.0
    if isinstance(bg, str) and bg == 'chk':
        base = _checker(im.width, im.height)
    else:
        base = np.array(bg, np.float32).reshape(1, 1, 3) / 255.0
    f = a[..., :3] * a[..., 3:4] + base * (1 - a[..., 3:4])
    return Image.fromarray((np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGB')

def content_bbox(final, pad=20, thr=0.02):
    a = np.asarray(final, np.float32) / 255.0
    ys, xs = np.nonzero(a[..., 3] > thr)
    x0, x1 = max(0, xs.min() - pad), min(final.width, xs.max() + 1 + pad)
    y0, y1 = max(0, ys.min() - pad), min(final.height, ys.max() + 1 + pad)
    return x0, y0, x1, y1

def make_big(final, bg=(0xF3, 0xF3, 0xF1), out_w=900):
    x0, y0, x1, y1 = content_bbox(final, pad=20)
    c = final.crop((x0, y0, x1, y1))
    im = _comp(c, bg)
    if im.width > out_w:
        im = im.resize((out_w, int(round(im.height * out_w / im.width))), Image.LANCZOS)
    return im

def make_preview(final):
    PW = 1000
    # --- 第一行：三底
    panels = []
    for bg in ['chk', (0x46, 0x64, 0xA0), (0xF3, 0xF3, 0xF1)]:
        p = _comp(final, bg).resize((330, int(330 * final.height / final.width)), Image.LANCZOS)
        panels.append(p)
    r1 = Image.new('RGB', (PW, max(p.height for p in panels)), (255, 255, 255))
    for i, p in enumerate(panels):
        r1.paste(p, (i * 334 + 1, 0))

    # --- 第二行：190px 真实尺度 (棋盘 / 深蓝 x2 放大)
    w190 = 190
    h190 = int(round(w190 * final.height / final.width))
    small = final.resize((w190, h190), Image.LANCZOS)
    s1 = _comp(small, 'chk')
    s2 = _comp(small, (0x46, 0x64, 0xA0)).resize((w190 * 2, h190 * 2), Image.NEAREST)
    r2 = Image.new('RGB', (PW, h190 * 2), (250, 250, 250))
    r2.paste(s1, (14, 4))
    r2.paste(s2, (236, 0))

    # --- 第三行：局部放大
    def crop(cx, cy, cw, ch, sc, bg=(0x46, 0x64, 0xA0)):
        x0 = int(cx - cw / 2); y0 = int(cy - ch / 2)
        c = final.crop((x0, y0, x0 + cw, y0 + ch))
        return _comp(c, bg).resize((int(cw * sc), int(ch * sc)), Image.LANCZOS)

    details = [
        (crop(505, 644, 290, 194, 1.72), 'eyes'),
        (crop(656, 782, 290, 194, 1.72), 'ball core shadow'),
        (crop(886, 116, 290, 194, 1.72), 'right ear tip'),
        (crop(500, 556, 290, 194, 1.72), 'knot + tails'),
        (crop(142, 356, 290, 194, 1.72), 'left ear curl'),
        (crop(360, 640, 290, 194, 1.72), 'ball rim + brow'),
    ]
    ch_ = max(d.height for d, _ in details)
    rows = (len(details) + 1) // 2
    r3 = Image.new('RGB', (PW, rows * (ch_ + 2)), (255, 255, 255))
    for i, (d, _) in enumerate(details):
        r3.paste(d, ((i % 2) * 500, (i // 2) * (ch_ + 2)))

    tot = Image.new('RGB', (PW, r1.height + r2.height + r3.height + 8), (255, 255, 255))
    tot.paste(r1, (0, 0)); tot.paste(r2, (0, r1.height + 2)); tot.paste(r3, (0, r1.height + r2.height + 6))
    return tot

def main():
    os.makedirs(DRAWN_DIR, exist_ok=True)
    os.makedirs(SCRATCH, exist_ok=True)
    render()
    final = downsample()
    p = os.path.join(DRAWN_DIR, 'creature_drawn.png')
    final.save(p)
    prev = make_preview(final)
    pp = os.path.join(DRAWN_DIR, 'creature_drawn_preview.jpg')
    prev.save(pp, quality=92, subsampling=0)
    big = make_big(final)
    bp = os.path.join(DRAWN_DIR, 'creature_drawn_big.jpg')
    big.save(bp, quality=94, subsampling=0)
    print('saved', p, final.size)
    print('saved', pp, prev.size)
    print('saved', bp, big.size)
    print('content bbox', content_bbox(final, pad=0))

if __name__ == '__main__':
    main()
