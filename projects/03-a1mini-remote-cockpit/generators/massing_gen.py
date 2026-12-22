#!/usr/bin/env python3
"""Stage 1A 灰模体块生成器 · 纯 Python · 无第三方 3D 库依赖

直接拼 binary STL（box / cylinder / frustum 三种基本体 + 合并导出），
供 tools/fab_render/greybox_render.py 做 3/4 灰模渲染与 1:1 正交三视图。

用法：
  py -3 generators/massing_gen.py --option a1-top    --out-dir design/massing/a1-top
  py -3 generators/massing_gen.py --option a1-back   --out-dir design/massing/a1-back
  py -3 generators/massing_gen.py --option p1s-hook  --out-dir design/massing/p1s-hook
"""
from __future__ import annotations
import argparse
import struct
import sys
from pathlib import Path
from typing import List, Tuple

# ---------------------------------------------------------------------------
# Binary STL writer (minimal)
# ---------------------------------------------------------------------------

def _to_bytes(*floats: float) -> bytes:
    return struct.pack(f"<{len(floats)}f", *floats)


def _normal(v0: Tuple[float, float, float],
            v1: Tuple[float, float, float],
            v2: Tuple[float, float, float]) -> Tuple[float, float, float]:
    def sub(a, b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])
    def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
    def norm(a):
        m = (a[0]**2 + a[1]**2 + a[2]**2) ** 0.5 or 1.0
        return (a[0]/m, a[1]/m, a[2]/m)
    return norm(cross(sub(v1, v0), sub(v2, v0)))


def _box_tris(cx: float, cy: float, cz: float,
              sx: float, sy: float, sz: float) -> List[Tuple]:
    """中心 (cx,cy,cz)，尺寸 sx×sy×sz"""
    hx, hy, hz = sx/2, sy/2, sz/2
    p = [
        (cx-hx, cy-hy, cz-hz), (cx+hx, cy-hy, cz-hz),
        (cx+hx, cy+hy, cz-hz), (cx-hx, cy+hy, cz-hz),
        (cx-hx, cy-hy, cz+hz), (cx+hx, cy-hy, cz+hz),
        (cx+hx, cy+hy, cz+hz), (cx-hx, cy+hy, cz+hz),
    ]
    faces = [
        (p[0], p[3], p[2], p[1]),  # bottom
        (p[4], p[5], p[6], p[7]),  # top
        (p[0], p[1], p[5], p[4]),  # front
        (p[2], p[3], p[7], p[6]),  # back
        (p[1], p[2], p[6], p[5]),  # right
        (p[3], p[0], p[4], p[7]),  # left
    ]
    out = []
    for f in faces:
        n = _normal(f[0], f[1], f[2])
        out += [(n, f[0], f[1], f[2]),
                (n, f[0], f[2], f[3])]
    return out


def _cylinder_tris(cx: float, cy: float, z0: float, z1: float,
                   r: float, segs: int = 32) -> List[Tuple]:
    """圆柱，轴沿 Z，高度 z1-z0"""
    import math
    out = []
    # 侧面
    for i in range(segs):
        a0 = 2*math.pi*i/segs
        a1 = 2*math.pi*(i+1)/segs
        p0 = (cx+r*math.cos(a0), cy+r*math.sin(a0), z0)
        p1 = (cx+r*math.cos(a1), cy+r*math.sin(a1), z0)
        p2 = (cx+r*math.cos(a1), cy+r*math.sin(a1), z1)
        p3 = (cx+r*math.cos(a0), cy+r*math.sin(a0), z1)
        n = _normal(p0, p1, p2)
        out += [(n, p0, p1, p2), (n, p0, p2, p3)]
    # 顶面 (z=z1)
    for i in range(segs):
        a0 = 2*math.pi*i/segs
        a1 = 2*math.pi*(i+1)/segs
        pc = (cx, cy, z1)
        p0 = (cx+r*math.cos(a0), cy+r*math.sin(a0), z1)
        p1 = (cx+r*math.cos(a1), cy+r*math.sin(a1), z1)
        n = (0, 0, 1)
        out += [(n, pc, p0, p1)]
    # 底面 (z=z0) - 反序
    for i in range(segs):
        a0 = 2*math.pi*i/segs
        a1 = 2*math.pi*(i+1)/segs
        pc = (cx, cy, z0)
        p0 = (cx+r*math.cos(a0), cy+r*math.sin(a0), z0)
        p1 = (cx+r*math.cos(a1), cy+r*math.sin(a1), z0)
        n = (0, 0, -1)
        out += [(n, pc, p1, p0)]
    return out


def _frustum_tris(cx: float, cy: float, z0: float, z1: float,
                  r_bot: float, r_top: float, segs: int = 32) -> List[Tuple]:
    """截锥台，底部 r_bot 在 z0，顶部 r_top 在 z1"""
    import math
    out = []
    for i in range(segs):
        a0 = 2*math.pi*i/segs
        a1 = 2*math.pi*(i+1)/segs
        pb0 = (cx+r_bot*math.cos(a0), cy+r_bot*math.sin(a0), z0)
        pb1 = (cx+r_bot*math.cos(a1), cy+r_bot*math.sin(a1), z0)
        pt1 = (cx+r_top*math.cos(a1), cy+r_top*math.sin(a1), z1)
        pt0 = (cx+r_top*math.cos(a0), cy+r_top*math.sin(a0), z1)
        n = _normal(pb0, pb1, pt1)
        out += [(n, pb0, pb1, pt1), (n, pb0, pt1, pt0)]
    # 顶面
    for i in range(segs):
        a0 = 2*math.pi*i/segs
        a1 = 2*math.pi*(i+1)/segs
        pc = (cx, cy, z1)
        p0 = (cx+r_top*math.cos(a0), cy+r_top*math.sin(a0), z1)
        p1 = (cx+r_top*math.cos(a1), cy+r_top*math.sin(a1), z1)
        out += [((0,0,1), pc, p0, p1)]
    # 底面
    for i in range(segs):
        a0 = 2*math.pi*i/segs
        a1 = 2*math.pi*(i+1)/segs
        pc = (cx, cy, z0)
        p0 = (cx+r_bot*math.cos(a0), cy+r_bot*math.sin(a0), z0)
        p1 = (cx+r_bot*math.cos(a1), cy+r_bot*math.sin(a1), z0)
        out += [((0,0,-1), pc, p1, p0)]
    return out


def merge_and_write(path: Path,
                    parts: List[Tuple[str, List[Tuple]]]) -> None:
    """parts: [(name, tris_list)]  合并写入 binary STL"""
    path.parent.mkdir(parents=True, exist_ok=True)
    all_tris = []
    for _name, tris in parts:
        all_tris.extend(tris)
    header = b"massing_gen.py greybox".ljust(80, b"\x00")
    n = len(all_tris)
    with open(path, "wb") as f:
        f.write(header)
        f.write(struct.pack("<I", n))
        for nrm, v0, v1, v2 in all_tris:
            f.write(_to_bytes(*nrm))
            f.write(_to_bytes(*v0))
            f.write(_to_bytes(*v1))
            f.write(_to_bytes(*v2))
            f.write(struct.pack("<H", 0))
    print(f"[MASSING] Wrote {n} triangles → {path}")


# ---------------------------------------------------------------------------
# 方案 A · A1 mini 托架 A：立柱顶端立杆 + 悬臂（正面俯视镜头）
# ---------------------------------------------------------------------------
def option_a1_top_anchor() -> Tuple[str, List[Tuple[str, List]]]:
    """方案 A · A1 mini 托架：56×56×20 方形套筒 + Y 方向伸臂（打印机后方）

    用户设计思路（PIT-003 + 2026-12-21 三张实拍图确认）：
      - 套筒内孔 50×50 × 高 20 mm，直接套立柱顶端
      - 前侧正中开口卡 17.5×15 mm 导轨端头盖子（天然防脱）
      - 侧向伸臂向 Y 负方向（打印机**后方**）伸出 ← 关键：避开横梁 X 行程
    几何安全：横梁 X 行程全程在立柱正前方，伸臂向后 = 零重叠。
    用户实拍图确认：横梁从立柱向右前延伸（X+Y+方向），工具头在其上移动。
    """
    parts = []
    # ===== Z 立柱（固定锚点）=====
    parts.append(("z-pillar", _box_tris(0, 0, 60, 50, 50, 120)))   # Z=0~120
    parts.append(("z-top-plate", _box_tris(0, 0, 123, 50, 50, 6)))  # 顶板 Z=120~126
    parts.append(("z-rail-groove", _box_tris(0, -25, 126, 17.4, 8, 6)))  # 导轨槽前侧正中

    # ===== 套筒（套立柱顶端，内孔 50×50，壁厚 3 mm，高 20 mm）=====
    # 套筒外尺寸 56×56，中心 XY 与立柱对齐
    # 套筒从顶板顶向上 20 mm：Z=123~143
    # 前壁（朝向横梁/打印床，Y 负方向）正中留 20 mm 开口卡导轨端头盖子
    parts.append(("sleeve-front-L", _box_tris(-18, -26.5, 133, 20, 3, 20)))  # 前壁左段
    parts.append(("sleeve-front-R", _box_tris( 18, -26.5, 133, 20, 3, 20)))  # 前壁右段
    parts.append(("sleeve-back",    _box_tris(0,  26.5, 133, 56, 3, 20)))   # 后壁（朝向打印机后方，Y+）
    parts.append(("sleeve-left",    _box_tris(-26.5, 0, 133, 3, 56, 20)))
    parts.append(("sleeve-right",   _box_tris( 26.5, 0, 133, 3, 56, 20)))
    parts.append(("sleeve-top",     _box_tris(0, 0, 142, 56, 56, 2)))

    # ===== 侧向伸臂（从套筒后壁 Y=26.5 向 Y 负方向伸出到盒子前端 Y=-10）=====
    # 伸臂长度 = 26.5 - (-10) = 36.5 mm，中心 Y = (26.5 + (-10))/2 = 8.25
    parts.append(("boom-arm", _box_tris(0, 8, 133, 6, 36.5, 6)))

    # ===== 通用盒子本体（130×90×100），放在立柱后方 =====
    # 中心 XY=(0, -55) → Y=-100~-10，摄像头朝前（Y+方向）对准打印床
    parts.append(("pod-body", _box_tris(0, -55, 50, 130, 90, 100)))
    parts.append(("pod-top-front", _box_tris(0, -55, 103, 128, 88, 6)))
    # 摄像头前框（盒子前端 Y=-10 处，朝前对准打印床）
    parts.append(("cam-lens", _cylinder_tris(0, -10, 40, 80, 18)))
    parts.append(("cam-hood-top", _frustum_tris(0, -10, 72, 82, 22, 12)))

    # ===== 连接：盒子前端 tie 块 + 手拧螺钉 =====
    parts.append(("boom-tie", _box_tris(0, -10, 130, 8, 8, 14)))
    parts.append(("knob-screw", _cylinder_tris(0, -10, 128, 134, 7)))

    return ("a1-top-anchor", parts)


# ---------------------------------------------------------------------------
# 方案 B · A1 mini 托架 B：基座后部立杆（更低锚点，更长悬臂）
# ---------------------------------------------------------------------------
def option_a1_back_anchor() -> Tuple[Path, List[Tuple[str, List]]]:
    parts = []
    # 通用盒子本体
    parts.append(("pod-body", _box_tris(0, 0, 50, 130, 90, 100)))
    parts.append(("pod-top-front", _box_tris(0, 0, 103, 128, 88, 6)))
    parts.append(("cam-lens", _cylinder_tris(-52, 0, 40, 80, 18)))
    parts.append(("cam-hood-top", _frustum_tris(-52, 0, 72, 82, 22, 12)))
    # 基座后部立杆（锚点更低、更靠后）
    parts.append(("rear-post", _box_tris(95, -35, 15, 10, 10, 200)))
    parts.append(("rear-cap", _cylinder_tris(95, -35, 213, 220, 14)))
    # 托架悬臂（从立杆顶水平向前伸出）
    parts.append(("boom-vert", _box_tris(95, -35, 240, 8, 8, 40)))
    parts.append(("boom-horiz", _box_tris(-10, -35, 260, 130, 8, 8)))
    parts.append(("boom-tie", _box_tris(-65, -35, 264, 8, 8, 6)))
    parts.append(("knob-screw", _cylinder_tris(-65, -35, 264, 270, 8)))
    return ("a1-back-anchor", parts)


# ---------------------------------------------------------------------------
# 方案 C · P1S 卡钩夹具：双卡钩挂顶部门架横梁（固定件！）
# ---------------------------------------------------------------------------
def option_p1s_hook() -> Tuple[Path, List[Tuple[str, List]]]:
    parts = []
    # 通用盒子本体 + 卡钩方向朝后（挂在顶部门架横梁上）
    parts.append(("pod-body", _box_tris(0, 0, 50, 130, 90, 100)))
    parts.append(("pod-top-front", _box_tris(0, 0, 103, 128, 88, 6)))
    parts.append(("cam-lens", _cylinder_tris(-52, 0, 40, 80, 18)))
    parts.append(("cam-hood-top", _frustum_tris(-52, 0, 72, 82, 22, 12)))
    # 两个卡钩（挂在顶部门架横梁上，横梁假设在 Z=165 处，沿 X 方向延伸）
    # 卡钩 L 形：垂臂 + 水平钩头
    for ix, xoff in enumerate([-28, 28]):
        # 垂臂（向上伸到横梁高度）
        parts.append((f"hook-vert-{ix}",
                       _box_tris(xoff, -35, 145, 8, 8, 70)))  # 到 z=180
        # 钩头（向后弯，钩住横梁上沿）
        parts.append((f"hook-head-{ix}",
                       _box_tris(xoff, -35, 178, 8, 14, 6)))  # 向后伸 14
    # 手拧螺钉（从下往上顶紧横梁下沿）
    for ix, xoff in enumerate([-28, 28]):
        parts.append((f"knob-{ix}", _cylinder_tris(xoff, -35, 138, 145, 7)))
    # 托架连接板（从盒子顶边伸到钩头）
    parts.append(("hook-plate", _box_tris(0, -35, 128, 70, 8, 14)))
    return ("p1s-hook", parts)


OPTIONS = {
    "a1-top": option_a1_top_anchor,
    "a1-back": option_a1_back_anchor,
    "p1s-hook": option_p1s_hook,
}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--option", required=True, choices=list(OPTIONS.keys()))
    p.add_argument("--out-dir", required=True, type=Path)
    args = p.parse_args()

    slug, parts = OPTIONS[args.option]()
    out_path = args.out_dir / f"{slug}.stl"
    merge_and_write(out_path, parts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
