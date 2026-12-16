"""生成人工点数复核用的时间轴帧条图。

用途：把一段视频按固定时间间隔抽帧、裁到人体区域、拼成网格图，
供人工逐帧判读动作次数与底部时刻。图中不叠加任何算法输出
（不画膝角、不画分段、不画阈值线），避免判读被算法结论污染。

输入：视频文件与对应的关键点缓存（.npz，仅用于确定裁剪框，不参与判读）。
输出：data/processed/manual/strips/<段名>_p<页码>.jpg

用法：
  .venv\\Scripts\\python.exe tools\\make_review_strips.py --raw data\\raw_multi\\squat ^
      --cache data\\processed\\multi\\landmarks_cache --interval 0.5
"""

import argparse
import glob
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

DEFAULT_RAW = os.path.join("data", "raw_multi", "squat")
DEFAULT_CACHE = os.path.join("data", "processed", "multi", "landmarks_cache")
DEFAULT_OUT = os.path.join("data", "processed", "manual", "strips")


def body_box(landmarks, width, height, margin=0.08, vis_min=0.3):
    """由关键点序列求全段统一的人体包围盒（像素坐标）。

    取全段可见点的并集，而非逐帧裁剪——逐帧裁剪会让站立帧与下蹲帧的
    尺度不同，拼在一起反而难判读。统一框保证同一段内每格可比。
    """
    arr = np.asarray(landmarks, dtype=np.float64)
    pts = arr[..., :2].copy()
    vis = arr[..., 3]
    pts[..., 0] *= width
    pts[..., 1] *= height
    good = np.isfinite(pts[:, :, 0]) & (vis > vis_min)
    xs = pts[..., 0][good]
    ys = pts[..., 1][good]
    if xs.size == 0:
        return 0, 0, width, height
    x0, x1 = float(xs.min()), float(xs.max())
    y0, y1 = float(ys.min()), float(ys.max())
    pad = margin * max(x1 - x0, y1 - y0)
    x0 = max(0.0, x0 - pad)
    y0 = max(0.0, y0 - pad)
    x1 = min(float(width), x1 + pad)
    y1 = min(float(height), y1 + pad)
    return int(x0), int(y0), max(1, int(x1 - x0)), max(1, int(y1 - y0))


def load_cache(path):
    with np.load(path) as data:
        return (data["landmarks"].astype(np.float32),
                int(data["width"]), int(data["height"]))


def make_strips(video_path, cache_path, out_dir, interval, cols, rows, thumb_h,
                start_time=0.0, end_time=None, tag="", jpeg_quality=90):
    landmarks, width, height = load_cache(cache_path)
    name = os.path.splitext(os.path.basename(video_path))[0]

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频：{video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()

    x0, y0, bw, bh = body_box(landmarks, width, height)
    # 过窄的裁剪框（正面或远机位）会把单格压得太扁，标签也放不下。
    # 向两侧补背景到最小宽高比，人体仍居中。
    min_ratio = 0.62
    if bw / bh < min_ratio:
        target_w = min(width, int(round(min_ratio * bh)))
        x0 = max(0, min(x0 - (target_w - bw) // 2, width - target_w))
        bw = target_w
    thumb_w = max(1, int(round(thumb_h * bw / bh)))

    # 客观尺子：肩中点相对本段最高位置的下降幅度，以躯干长为单位。
    # 这是几何量，不是算法判定，仅用于帮判读者在正面机位下分辨站立与下蹲。
    arr = np.asarray(landmarks, dtype=np.float64)
    shoulder_y = (arr[:, 11, 1] + arr[:, 12, 1]) / 2.0 * height
    hip_y = (arr[:, 23, 1] + arr[:, 24, 1]) / 2.0 * height
    usable = np.isfinite(shoulder_y) & np.isfinite(hip_y)
    torso = float(np.median((hip_y - shoulder_y)[usable])) if usable.any() else 0.0
    y_top = float(np.nanmin(shoulder_y[usable])) if usable.any() else 0.0

    def drop_label(fid):
        """该帧肩部相对最高点的下降幅度，以躯干长为单位（%）。"""
        if not (0 <= fid < shoulder_y.size) or not np.isfinite(shoulder_y[fid]):
            return "d=--"
        if torso <= 1.0:
            return "d=--"
        return "d=%+.0f%%" % ((shoulder_y[fid] - y_top) / torso * 100.0)

    step = max(1, int(round(interval * fps)))
    first = max(0, int(round(start_time * fps)))
    last = total if end_time is None else min(total, int(round(end_time * fps)))
    frame_ids = list(range(first, last, step))
    per_page = cols * rows
    pages = (len(frame_ids) + per_page - 1) // per_page

    cap = cv2.VideoCapture(video_path)
    tag_h = 16
    gap = 6
    written = []

    for page in range(pages):
        chunk = frame_ids[page * per_page : (page + 1) * per_page]
        grid = np.full(
            (rows * (thumb_h + tag_h + gap) + gap,
             cols * (thumb_w + gap) + gap, 3),
            245, dtype=np.uint8,
        )
        for slot, fid in enumerate(chunk):
            cap.set(cv2.CAP_PROP_POS_FRAMES, fid)
            ok, frame = cap.read()
            if not ok:
                continue
            crop = frame[y0 : y0 + bh, x0 : x0 + bw]
            if crop.size == 0:
                continue
            thumb = cv2.resize(crop, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
            r, c = divmod(slot, cols)
            gx = gap + c * (thumb_w + gap)
            gy = gap + r * (thumb_h + tag_h + gap)
            grid[gy : gy + thumb_h, gx : gx + thumb_w] = thumb
            label = f"t={fid / fps:.1f}s #{fid}  {drop_label(fid)}"
            cv2.putText(grid, label, (gx + 2, gy + thumb_h + 12),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 40, 40), 1, cv2.LINE_AA)
        cap.release()
        cap = cv2.VideoCapture(video_path)

        os.makedirs(out_dir, exist_ok=True)
        suffix = f"_{tag}" if tag else ""
        out_path = os.path.join(out_dir, f"{name}{suffix}_p{page + 1}.jpg")
        cv2.imwrite(out_path, grid, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        written.append((out_path, len(chunk), chunk[0] / fps, chunk[-1] / fps))

    cap.release()
    return {
        "name": name, "fps": fps, "frames": total, "duration": total / fps,
        "box": (x0, y0, bw, bh), "thumb": (thumb_w, thumb_h),
        "sampled": len(frame_ids), "interval": interval, "pages": written,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="生成人工点数复核帧条图")
    parser.add_argument("--raw", default=DEFAULT_RAW, help="视频目录")
    parser.add_argument("--cache", default=DEFAULT_CACHE, help="关键点缓存目录")
    parser.add_argument("--out-dir", default=DEFAULT_OUT)
    parser.add_argument("--interval", type=float, default=0.5, help="抽帧间隔（秒）")
    parser.add_argument("--cols", type=int, default=8)
    parser.add_argument("--rows", type=int, default=8)
    parser.add_argument("--thumb-h", type=int, default=200, help="单格高度（像素）")
    parser.add_argument("--only", default=None, help="只处理名称含该子串的段")
    parser.add_argument("--exclude", default=None,
                        help="排除清单文件，每行一个文件基名（不含扩展名）")
    parser.add_argument("--start", type=float, default=0.0, help="起始时刻（秒）")
    parser.add_argument("--end", type=float, default=None, help="结束时刻（秒），缺省到片尾")
    parser.add_argument("--tag", default="", help="输出文件名附加标记")
    args = parser.parse_args()

    found = glob.glob(os.path.join(args.raw, "*.mp4")) + \
        glob.glob(os.path.join(args.raw, "*.mov"))
    videos = sorted(found)
    if args.exclude and os.path.isfile(args.exclude):
        names = set()
        with open(args.exclude, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    names.add(line)
        videos = [v for v in videos
                  if os.path.splitext(os.path.basename(v))[0] not in names]
    if args.only:
        videos = [v for v in videos if args.only in os.path.basename(v)]
    if not videos:
        print(f"未找到视频：{args.raw}")
        return 1

    window = f"{args.start:.1f}s ~ " + (f"{args.end:.1f}s" if args.end else "片尾")
    print(f"抽帧间隔 {args.interval}s   网格 {args.cols}x{args.rows}   "
          f"单格 {args.thumb_h}px   时间窗 {window}")
    print("=" * 88)
    total_pages = 0
    for path in videos:
        name = os.path.splitext(os.path.basename(path))[0]
        cache_path = os.path.join(args.cache, f"{name}.npz")
        if not os.path.exists(cache_path):
            print(f"{name:18s} 缺少缓存 {cache_path}，跳过")
            continue
        info = make_strips(path, cache_path, args.out_dir, args.interval,
                           args.cols, args.rows, args.thumb_h,
                           start_time=args.start, end_time=args.end, tag=args.tag)
        total_pages += len(info["pages"])
        print(f"{name:18s} {info['duration']:6.1f}s  {info['frames']:5d}帧  "
              f"抽 {info['sampled']:4d} 格  裁剪框 {info['box'][2]}x{info['box'][3]}  "
              f"→ {len(info['pages'])} 张")
        for out_path, count, t0, t1 in info["pages"]:
            print(f"    {os.path.basename(out_path):28s} {count:3d}格  "
                  f"{t0:6.1f}s ~ {t1:6.1f}s")
    print("=" * 88)
    print(f"合计 {len(videos)} 段，{total_pages} 张图，输出目录 {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
