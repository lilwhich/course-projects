"""给三个支撑模块的讲解副本插入注释块（不改动任何原有代码行）。

用法：
    .venv\\Scripts\\python.exe tools/_inject_support_notes.py
"""

from __future__ import annotations

import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_DIR = os.path.join(ROOT, "主代码")
SOURCE_DIR = os.path.join(ROOT, "src")

# 文件 → [(锚点, 注释块)]
PLAN: dict[str, list[tuple[str, str]]] = {
    "skeleton.py": [
        ("", """# ──────────────────────────────────────────────────────────────────────
#  支撑件 · skeleton.py —— 画骨架与画面文字
#
#  它不参与任何计算，只负责「把已经算出来的东西画到画面上」。
#  放进讲解目录，是因为答辩演示时画面上那些骨架和数字都出自这里。
#
#  一个必须知道的约定：
#    ★ OpenCV 的 putText 用 Hershey 矢量字体，**没有中文字形**。
#      写中文会变成一排方块。所以画面 HUD 与图内文字一律只用 ASCII。
#      报告里那些带中文的图表是用 matplotlib 画的，而 matplotlib 的默认字体
#      同样没有中文——两处都要注意，这是踩过的坑。
#
#  另一个设计点：
#    不直接用 mediapipe 的 drawing_utils，而是自己写连接表。
#    理由是这套连接要能按动作裁剪：深蹲只看下肢与躯干，
#    引体重点在上肢，现成的全量绘制给不了这种取舍。
# ──────────────────────────────────────────────────────────────────────
"""),
        ("def landmarks_to_pixels(", """# 关键点 → 像素坐标。
# 与 features.to_pixel_coords 是同一个换算，但它只做单帧、只为画图服务。
# 两处都存在的代价是「同一件事写了两遍」，但绘图不该去 import 特征模块，
# 那是反向依赖。
"""),
        ("def draw_pose(", """# 画骨架：按连接表把关键点连成线段，再画点。
# 可见度低于阈值的点不画——画出来会误导人以为那里有检测结果。
"""),
        ("def draw_hud(", """# 在左上角画几行等宽 ASCII 文字（帧号、耗时、计数）。
# 参数是字符串列表，调用方决定写什么，这里只管排版。
"""),
    ],
    "landmarks_io.py": [
        ("", """# ──────────────────────────────────────────────────────────────────────
#  支撑件 · landmarks_io.py —— 关键点序列的 CSV 落盘与回读
#
#  为什么需要它？
#    姿态估计是整条链路里最慢的一步（约占九成时间）。
#    调参时同一段视频要反复跑十几次，每次重新推理一遍太浪费。
#    所以第一次跑完就把关键点存成 CSV，之后调参直接读 CSV，
#    几秒钟就能出结果——批量回归能跑得动，全靠这一层。
#
#  格式：每帧一行，frame, time_s, 然后 33 个点的 x/y/z/vis，
#        共 2 + 33×4 = 134 列。
#  frame 一律 0 起，与源帧号、与输出视频的帧号三方对齐。
# ──────────────────────────────────────────────────────────────────────
"""),
        ("def write_row(", """# 写一行。landmarks 为 None（未检出人体）时整行填 NaN，
# 不填 0——0 会被下游当成「坐标在图像原点」，是最坏的一类假数据。
"""),
        ("def read_landmarks_csv(", """# 读回 CSV，还原成与推理输出同形状的数组，
# 这样下游代码不用区分「数据是刚推理的」还是「从 CSV 读的」。
"""),
    ],
    "video_source.py": [
        ("", """# ──────────────────────────────────────────────────────────────────────
#  支撑件 · video_source.py —— 视频输入的统一入口
#
#  它把「摄像头」和「视频文件」抽象成同一个 VideoSource 接口，
#  于是上层算法完全不关心数据是实时的还是离线的——
#  这是同一个 analyze 逻辑既能跑离线素材、又能接摄像头的前提。
#
#  本机踩过的坑（很有用，答辩被问「为什么这么写」时能答上）：
#    · 摄像头 index 0，必须用默认后端或 cv2.CAP_MSMF，
#      用 CAP_DSHOW 直接打不开；
#    · Windows 下 cv2.VideoCapture 读不了中文路径，
#      所以项目里所有素材文件名都用 ASCII。
# ──────────────────────────────────────────────────────────────────────
"""),
        ("class VideoSource(ABC):", """# 抽象基类：只规定「要有哪几个方法」，不管怎么实现。
# 上层拿到的是一个 VideoSource，可以 read()、可以取 fps，
# 至于是从硬盘读还是从摄像头读，它不知道也不该知道。
"""),
        ("class FileVideoSource(VideoSource):", """# 视频文件实现。离线分析全部走这个类。
# 除了 read()，它还提供 frame_count —— 进度条要用，
# 但摄像头没有总帧数，所以这个属性只在文件源上有意义。
"""),
        ("class CameraVideoSource(VideoSource):", """# 摄像头实现。实时窗口走这个类。
# 注意：摄像头没有「总帧数」，frame_count 返回 0 或估计值，
# 所以实时场景不要依赖进度百分比，只能用「已处理多少帧」。
"""),
        ("def open_video_source(", """# 工厂函数：给一个路径就开文件，给一个整数就开摄像头。
# 上层不用写 if isinstance 判断。
"""),
    ],
}


def inject(name: str, blocks: list[tuple[str, str]]) -> int:
    with io.open(os.path.join(SOURCE_DIR, name), encoding="utf-8") as handle:
        lines = handle.read().split("\n")

    out: list[str] = []
    used: set[str] = set()

    # 空锚点 = 插在文件最前面；其余插在匹配行之前
    for anchor, note in blocks:
        if anchor == "":
            out.append(note.rstrip("\n"))
            used.add(anchor)

    for line in lines:
        stripped = line.strip()
        for anchor, note in blocks:
            if anchor and anchor not in used and stripped.startswith(anchor):
                out.append(note.rstrip("\n"))
                used.add(anchor)
                break
        out.append(line)

    with io.open(os.path.join(TARGET_DIR, name), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(out))

    missing = [a for a, _ in blocks if a not in used]
    print(f"{name}: 插入 {len(used)}/{len(blocks)} 处" + (f"，未匹配 {missing}" if missing else ""))
    return 0 if not missing else 1


def main() -> int:
    code = 0
    for name, blocks in PLAN.items():
        code |= inject(name, blocks)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
