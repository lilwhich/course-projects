"""多段合并的人工点数复核图。

与 make_review_strips.py 的差别：那个工具一段一页，57 段俯卧撑素材会产出
数十张图。本工具把多段拼进同一页：每段占一个「行带」，带内按时间顺序排列
抽样帧，行带左侧标段名，每格标时间戳。

裁剪范围取上半身（腕—肩—髋），因为俯卧撑判读靠肘部弯曲程度，不必看全长
身体；上半身接近方形，比全长身体的 3:1 横幅在小格子里更清楚。

图中不叠加任何算法输出（不画关节角、不画阈值线、不画分段），
判读不被算法结论污染。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_review_montage.py \\
        --raw data/raw_multi/pushup \\
        --cache data/processed/pushup/landmarks_cache \\
        --exclude data/processed/pushup/exclude.txt \\
        --out-dir data/processed/manual/pushup_montage \\
        --per-clip 20 --cols 8
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

DEFAULT_OUT = os.path.join("data", "processed", "manual", "pushup_montage")
L_SHOULDER, R_SHOULDER = 11, 12
L_ELBOW, R_ELBOW = 13, 14
L_WRIST, R_WRIST = 15, 16
L_HIP, R_HIP = 23, 24


def load_cache(path):
    with np.load(path) as data:
        return (data["landmarks"].astype(np.float32),
                int(data["width"]), int(data["height"]))


def upper_box(landmarks, width, height, margin=0.12, vis_min=0.3):
    """上半身包围盒：腕、肘、肩、髋的可见点并集，再向外扩边。

    全段统一取框（不逐帧裁剪），保证同一段内每格尺度一致、可比。
    """
    arr = np.asarray(landmarks, dtype=np.float64)
    pts = arr[..., :2].copy()
    vis = arr[..., 3]
    pts[..., 0] *= width
    pts[..., 1] *= height
    idx = [L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST, L_HIP, R_HIP]
    good = np.isfinite(pts[:, idx, 0]) & (vis[:, idx] > vis_min)
    xs = pts[:, idx, 0][good]
    ys = pts[:, idx, 1][good]
    if xs.size == 0:
        return 0, 0, width, height
    x0, x1 = float(xs.min()), float(xs.max())
    y0, y1 = float(ys.min()), float(ys.max())
    side = max(x1 - x0, y1 - y0)
    pad = margin * side
    x0, y0 = max(0.0, x0 - pad), max(0.0, y0 - pad)
    x1, y1 = min(float(width), x1 + pad), min(float(height), y1 + pad)
    return int(x0), int(y0), max(1, int(x1 - x0)), max(1, int(y1 - y0))


def sample_frames(duration, fps, per_clip, base_interval):
    """该段的抽样帧号。段长时钟隔按 per_clip 上限放大，避免长段挤占版面。"""
    interval = max(base_interval, duration / max(per_clip, 1))
    step = max(1, int(round(interval * fps)))
    total = int(round(duration * fps))
    return list(range(0, max(total, 1), step))[:per_clip]


def build_clip(path, cache_dir, per_clip, base_interval, thumb_h, margin):
    """返回该段的行带数据：[(帧号, 裁剪图 BGR)]、格宽、fps、段名。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    cache_path = os.path.join(cache_dir, f"{stem}.npz")
    if not os.path.isfile(cache_path):
        return None
    landmarks, width, height = load_cache(cache_path)

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return None
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total / fps if fps > 0 else 0.0

    x0, y0, bw, bh = upper_box(landmarks, width, height, margin)
    thumb_w = max(1, int(round(thumb_h * bw / bh)))

    frames = []
    for fid in sample_frames(duration, fps, per_clip, base_interval):
        cap.set(cv2.CAP_PROP_POS_FRAMES, fid)
        ok, frame = cap.read()
        if not ok:
            continue
        crop = frame[y0 : y0 + bh, x0 : x0 + bw]
        if crop.size == 0:
            continue
        frames.append((fid, cv2.resize(crop, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)))
    cap.release()
    return {"stem": stem, "fps": fps, "frames": frames,
            "thumb_w": thumb_w, "duration": duration}


def main() -> int:
    parser = argparse.ArgumentParser(description="多段合并的人工点数复核图")
    parser.add_argument("--raw", required=True, help="视频目录")
    parser.add_argument("--cache", required=True, help="关键点缓存目录")
    parser.add_argument("--out-dir", default=DEFAULT_OUT)
    parser.add_argument("--exclude", default=None, help="排除清单文件")
    parser.add_argument("--interval", type=float, default=0.5, help="基准抽帧间隔（秒）")
    parser.add_argument("--per-clip", type=int, default=20, help="每段最多抽几格")
    parser.add_argument("--cols", type=int, default=8, help="每行几格")
    parser.add_argument("--thumb-h", type=int, default=190, help="单格高度（像素）")
    parser.add_argument("--margin", type=float, default=0.12)
    parser.add_argument("--rows-per-page", type=int, default=22)
    parser.add_argument("--jpeg-quality", type=int, default=88)
    args = parser.parse_args()

    videos = sorted(glob.glob(os.path.join(args.raw, "*.mp4"))
                    + glob.glob(os.path.join(args.raw, "*.mov")))
    if args.exclude and os.path.isfile(args.exclude):
        names = set()
        with open(args.exclude, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    names.add(line)
        videos = [v for v in videos
                  if os.path.splitext(os.path.basename(v))[0] not in names]
    if not videos:
        print(f"未找到视频：{args.raw}")
        return 1

    print(f"素材 {len(videos)} 段   基准间隔 {args.interval}s   每段上限 {args.per_clip} 格")
    print("=" * 96)
    clips = []
    for path in videos:
        info = build_clip(path, args.cache, args.per_clip, args.interval,
                          args.thumb_h, args.margin)
        if info is None or not info["frames"]:
            print(f"  {os.path.basename(path):24s} 跳过（缺缓存或读取失败）")
            continue
        clips.append(info)
        print(f"  {info['stem']:24s} {info['duration']:6.1f}s  "
              f"{len(info['frames']):3d} 格  单格 {info['thumb_w']}x{args.thumb_h}")

    gap = 8
    tag_h = 15
    row_h = args.thumb_h + tag_h + gap
    # 只让格宽取全体的最大值，行内对齐
    cell_w = max(c["thumb_w"] for c in clips)
    page_w = gap + args.cols * (cell_w + gap)
    label_w = 210
    os.makedirs(args.out_dir, exist_ok=True)

    pages, band, rows_used, page_no = [], [], 0, 1
    for clip in clips:
        need = (len(clip["frames"]) + args.cols - 1) // args.cols
        if rows_used + need > args.rows_per_page and band:
            pages.append(band); band, rows_used, page_no = [], 0, page_no + 1
        band.append((clip, need))
        rows_used += need
    if band:
        pages.append(band)

    for page_index, band in enumerate(pages):
        rows = sum(n for _, n in band)
        canvas = np.full((gap + rows * row_h + gap, label_w + page_w, 3), 246, dtype=np.uint8)
        cv2.putText(canvas, f"page {page_index + 1}/{len(pages)}   "
                            f"{args.cols} per row   interval>={args.interval}s",
                    (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 1, cv2.LINE_AA)
        y = 34
        for clip, need in band:
            cv2.putText(canvas, clip["stem"], (10, y + 18),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, (20, 20, 20), 1, cv2.LINE_AA)
            cv2.putText(canvas, f"{clip['duration']:.1f}s", (10, y + 36),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (90, 90, 90), 1, cv2.LINE_AA)
            cv2.putText(canvas, f"{len(clip['frames'])} frames", (10, y + 53),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (90, 90, 90), 1, cv2.LINE_AA)
            for i, (fid, thumb) in enumerate(clip["frames"]):
                r, c = divmod(i, args.cols)
                gx = label_w + gap + c * (cell_w + gap)
                gy = y + r * row_h
                th, tw = thumb.shape[:2]
                off = (cell_w - tw) // 2
                canvas[gy : gy + th, gx + off : gx + off + tw] = thumb
                # 时间戳压在格内，避免版面下方的小字在缩放后不可辨
                stamp = f"{fid / clip['fps']:.1f}s"
                (tw_px, th_px), _ = cv2.getTextSize(
                    stamp, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
                pad = 3
                bx0 = gx + off + 2
                by0 = gy + th - (th_px + 2 * pad + 2)
                cv2.rectangle(canvas, (bx0, by0), (bx0 + tw_px + 2 * pad, gy + th - 2),
                              (25, 25, 25), -1)
                cv2.putText(canvas, stamp, (bx0 + pad, gy + th - pad - 3),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
            y += need * row_h
        out = os.path.join(args.out_dir, f"pushup_montage_p{page_index + 1}.jpg")
        cv2.imwrite(out, canvas, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality])
        print(f"  → {os.path.basename(out)}  {canvas.shape[1]}x{canvas.shape[0]}  "
              f"{len(band)} 段 {rows} 行带")

    print("=" * 96)
    print(f"合计 {len(pages)} 页，输出目录 {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
