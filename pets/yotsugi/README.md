# 橙色小包裹（pi-pets 桌宠包）

斧乃木余接头顶的橙色小包裹 / 兔子布包，适配 pi-pets 插件
（`io.github.hawchou1995.pi-pets` 0.3.20）的 8×9 动画图集（每帧 192×208）。

当前生效的是 **A 抠图版**（已装进插件，库内 active = 橙色小包裹，revision `985e5da8…`，与 `build/spritesheet.png` 字节一致；用 `scripts/matte_hat1.py` + `scripts/warp_pet.py` 重跑可复现同一份字节）。自绘版只作留档，不再维护。

| 版本 | 角色来源 | 目录 |
|---|---|---|
| **A 抠图版**（当前已装入插件） | 从 `帽子1.png`（最清晰）抠出原画本体，保留全部明暗细节 | `build/hat_best.png` → `spritesheet.png` |
| **B 自绘版**（已放弃，未使用） | 程序化矢量重绘的尝试，两轮后仍偏规整、角色感不足 | `drawn/creature_drawn.png` |

## 文件

| 文件 | 说明 |
|---|---|
| `yotsugi-bundle.zip` | 抠图版的宠物包：`pet.json` + `spritesheet.png`（导入插件用这个） |
| `preview.gif` | 动图：idle → waiting → review → failed → jump |
| `preview_strip.png` | 逐帧拼图：idle / waiting / review 各 6 帧 |
| `preview_idle.png` | 待机帧 4× 放大 |
| `build/hat_best.png` | 抠好的原画本体（RGBA 422×376，平滑 alpha） |
| `build/hat_best_preview.jpg` | 抠图三底预览（棋盘 / 深蓝 / 浅灰） |
| `build/spritesheet.png` | 图集（1536×1872 = 8 列 × 9 行） |
| `drawn/` | 自绘版素材与预览（见其自身说明） |
| `scripts/` | 全流程脚本：抠图 / 形变图集 / 安装 / 自绘 |

## 流水线 A：抠图版

```bash
cd ~/workspace/pet-bundle
python3 scripts/matte_hat1.py   # 帽子1.png → build/hat_best.png（区域化形态学 + 平滑 alpha + 边缘去溢色）
python3 scripts/warp_pet.py     # → build/spritesheet.png、yotsugi-bundle.zip、预览图
node scripts/install.cjs        # 装进本机 pi-pets 宠物库并设为当前宠物
```

**抠图**（`scripts/matte.py` + `matte_hat1.py`）：按「暖色连通块」分离帽子与青蓝头发/白底 →
填洞（眼白）→ 去碎点 → **区域化形态学**（耳朵区只做 r=1 保住耳尖；球体区 r=2~3 抹掉压在边上的
头发残渣与缺口）→ alpha 用「模糊 + smoothstep」得到平滑曲线边缘（不是像素阶梯）→
边缘像素颜色用最近内部色外扩，去掉白底溢色。

**形变**（`scripts/warp_pet.py`）：不用分件拼贴（关节会裂缝），而是**一张连续的位移场**：

- 球体：挤压拉伸（横向缩放随高度衰减）、弓弯、倾斜、竖直位移、影子；
- 耳朵：绕「结」的枢轴按 `r^1.15` 逐段扭转（甩尾），权重在球体顶缘上方平滑过渡到 1；
- **垂直压缩只作用在球体上**，耳朵跟着结的位移走并保持自身长度（再叠加甩尾与轻微拉伸），
  所以落地压扁时耳朵不会一起被压平；
- 每帧用解析/迭代反向映射把目标像素映回原画采样，源与目标 1:1 采样（SS 自适应），
  既有原画明暗细节，又是真正的形变而非整图平移。

`warp_pet.py` 会自动挑「所有帧四周都留 ≥5px 透明边」的最大球宽（当前 74px，最差边距 6px），
星星按剪影空位自动放置。

## 行语义（由 `package/renderer/widget.js` 决定）

| 行 | 状态 | 帧数 | 动作 |
|---|---|---|---|
| 0 | idle 待机 | 6 | **完全静止**（6 帧同一张） |
| 1 / 2 | 拖动时小跑右 / 左 | 8 | 两个小跳：落地压扁、腾空拉伸，耳朵跟着甩 |
| 3 | 未使用（挥手） | — | 留空 |
| 4 | 指针悬停小跳 | 5 | 蓄力 → 弹起 → 顶点 → 下落 → 落地压扁 |
| 5 | failed 失败/中止 | 8 | 衰减的左右晃 + 双耳不对称甩动 |
| 6 | waiting 需要你处理 | 6 | 蹲 → 起跳拉伸 → 顶点（耳朵上扬）→ 下落 → 落地压扁 → 回弹 |
| 7 | running 运行中 | 6 | **完全静止**（不抢注意力） |
| 8 | review 完成待验收 | 6 | 跳得更高 + 轻微侧倾 + 三颗星 |

## 插件侧改动

`style.css` 里 `#atlas` 与 `.petMedia` 的 `image-rendering` 已从 `pixelated` 改为 `auto`：
图集是平滑画稿，不是像素画，`pixelated` 会在 1.5× 放大时产生锯齿。
- `compare_ab.jpg` — 抠图版（左）与自绘版（右）在 192×208 真实尺度、2 倍、深底、蓝底下的并排对比。
- 自绘版产物：`drawn/creature_drawn.png`（RGBA 1000×900，球宽 469px）、`drawn/creature_drawn_preview.jpg`、生成脚本 `scripts/draw_pet.py`（约 20s 重跑）。
- 抖动修复（插件 `widget.js`，0.3.21）：图集是用 `background-position` 裁帧的，一帧的步长若不是整设备像素
  （分数显示缩放，或分数尺寸），同一帧每 145ms 就会以不同的亚像素相位重采样 —— 即使一行 6 帧完全一样，
  看起来也像一直在抖。现在把宠物画框对齐到整设备像素（每列 8、每行按图集行数），并在尺寸/缩放变化时重新对齐。

## 备注

- 每帧 192×208，插件只接受 1536×1872（8×9）或 1536×2288（8×11）画布；本包用 8×9。
- `install.cjs` 直接调用插件的 `lib/import.cjs` 与 `lib/library.cjs`，结果与「宠物设置 → 导入 ZIP」
  一致；同一宠物重打包会换 zip 哈希（换 id），脚本会自动删掉同名旧条目。装完需在 PI Desktop 里
  重载 Pi Pets 插件（宠物库缓存在内存里）。
- 参考图中 `帽子1.png` 最清晰（梯度能量 9.7 vs 帽子2 的 5.7），所以抠图版取它做本体；`帽子2`
  作为动作/形变参考（悬空甩耳、挤压形态）。
