"""慢放对比卡：把同一段里最好与最差的一次动作并排慢放。

动机：平均分与逐次评分表都是数字，说不清「好」与「不好」差在哪里。把两次动作
的视频按同一机位裁剪、并排、放慢，各自叠上指标与分数，一眼即可比较。

选取规则：只从**未被剔除**的次里选（已驳回的伪动作与标记可疑的次不参与），
最高分与最低分各取一次。两次动作时间窗各自留 0.3 s 余量，按同一裁剪框输出。

裁剪框取两次动作窗口内关键点的并集，保证同一尺度可比。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools/make_compare_card.py \\
        --video data/raw/pullup_self_1.mp4 --config configs/pullup.json --adaptive \\
        --cache data/processed/sample/landmarks_cache \\
        --out data/processed/self/pullup_self_1_compare.mp4
"""

from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import config as config_module  # noqa: E402
import skeleton  # noqa: E402
import verify_stage6 as stage6  # noqa: E402
from video_source import FileVideoSource  # noqa: E402

TEXT = (245, 245, 245)
DIM = (170, 170, 170)
BEST = (120, 230, 120)
WORST = (110, 110, 245)


def body_box(landmarks: np.ndarray, width: int, height: int,
             frames: np.ndarray, margin: float = 0.10) -> tuple[int, int, int, int]:
    """给定帧号集合，求这些帧里关键点的并集包围盒（全段统一，保证同尺度）。"""
    pts = landmarks[frames][..., :2].copy()
    vis = landmarks[frames][..., 3]
    pts[..., 0] *= width
    pts[..., 1] *= height
    good = np.isfinite(pts[:, :, 0]) & (vis > 0.3)
    if not good.any():
        return 0, 0, width, height
    xs, ys = pts[..., 0][good], pts[..., 1][good]
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    pad = margin * max(x1 - x0, y1 - y0)
    x0 = max(0.0, x0 - pad); y0 = max(0.0, y0 - pad)
    x1 = min(float(width), x1 + pad); y1 = min(float(height), y1 + pad)
    return int(x0), int(y0), max(1, int(x1 - x0)), max(1, int(y1 - y0))


def main() -> int:
    parser = argparse.ArgumentParser(description="最好/最差单次并排慢放对比卡")
    parser.add_argument("--video", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--cache", default=None)
    parser.add_argument("--out", required=True)
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--depth-mode", choices=["absolute", "rom"], default=None)
    parser.add_argument("--speed", type=float, default=0.4, help="播放倍速，默认 0.4（放慢）")
    parser.add_argument("--panel-h", type=int, default=760, help="单侧画面高度（像素）")
    parser.add_argument("--pad-s", type=float, default=0.3, help="动作时间窗前后余量（秒）")
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    pose_config = config_module.load_pose_config()["pose"]

    cached = stage6.load_cached(args.video, args.cache) if args.cache else None
    if cached is not None:
        times, landmarks, width, height = cached
    else:
        times, landmarks, width, height = stage6.landmarks_from_video(args.video, pose_config)

    info = stage6.analyse(landmarks, times, width, height, action_config,
                          args.depth_mode, args.adaptive)
    report = info["report"]

    rejected_times = [e.time_s for e in list(getattr(info["counted"], "rejected", []))]
    candidates = []
    for rep in report.reps:
        if rep.flags or not np.isfinite(rep.score):
            continue
        if any(abs(rep.bottom_time - rt) <= 0.25 for rt in rejected_times):
            continue
        candidates.append(rep)
    if len(candidates) < 2:
        print(f"可用于对比的单次动作不足 2 次（得 {len(candidates)} 次），无法生成对比卡")
        return 1

    best = max(candidates, key=lambda r: r.score)
    worst = min(candidates, key=lambda r: r.score)
    print(f"最好：第 {best.index} 次  {best.score:.1f} 分   最差：第 {worst.index} 次  {worst.score:.1f} 分")

    source = FileVideoSource(args.video)
    source.open()
    fps = source.fps
    n_frames = source.frame_count or times.size

    def frame_range(rep) -> np.ndarray:
        a = int(round((max(0.0, rep.start_time - args.pad_s)) * fps))
        b = int(round(min(times[-1], rep.end_time + args.pad_s) * fps))
        a = max(0, min(a, n_frames - 1))
        b = max(a + 1, min(b + 1, n_frames))
        return np.arange(a, b)

    rng_best, rng_worst = frame_range(best), frame_range(worst)
    box = body_box(landmarks, width, height, np.concatenate([rng_best, rng_worst]))
    x0, y0, bw, bh = box
    scale = args.panel_h / float(bh)
    panel_w = max(2, int(round(bw * scale)))
    out_w = panel_w * 2 + 6

    pkeys = report.primary_keys()
    min_key = pkeys.get("min", "")
    stand_key = pkeys.get("stand", "")

    def panel(rep, frame: np.ndarray) -> np.ndarray:
        crop = frame[y0:y0 + bh, x0:x0 + bw]
        if crop.size == 0:
            crop = np.zeros((bh, bw, 3), dtype=np.uint8)
        return cv2.resize(crop, (panel_w, args.panel_h), interpolation=cv2.INTER_AREA)

    def annotate(img: np.ndarray, rep, colour, tag: str) -> None:
        lines = [
            f"{tag}  rep #{rep.index}   score {rep.score:.1f}",
            f"rep duration {rep.timings.get('rep_duration_s', float('nan')):.2f} s",
            f"{min_key.replace('_deg', '')} {rep.values.get(min_key, float('nan')):.1f} deg",
            f"{stand_key.replace('_deg', '')} {rep.values.get(stand_key, float('nan')):.1f} deg",
        ]
        for name, spec in report.metrics.items():
            if spec.get("kind") == "primary":
                continue
            col = spec.get("column", "")
            value = rep.values.get(col, float("nan"))
            if np.isfinite(value):
                lines.append(f"{col.replace('_deg', '').replace('_s', '')} {value:.1f}")
        cv2.rectangle(img, (0, 0), (panel_w, 22 + 26 * len(lines)), (18, 18, 18), -1)
        for i, text in enumerate(lines):
            org = (10, 30 + i * 26)
            cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                        (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                        colour if i == 0 else TEXT, 1, cv2.LINE_AA)

    writer = None
    written = 0
    speed = max(0.05, float(args.speed))

    # 两个窗口逐帧同步推进，短的一侧停在最后一帧
    source.release()
    cap = cv2.VideoCapture(args.video)
    panels: list[tuple[object, np.ndarray, object, tuple]] = []
    for rep, rng, colour, tag in ((best, rng_best, BEST, "BEST"),
                                  (worst, rng_worst, WORST, "WORST")):
        frames = []
        for fid in rng:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(fid))
            ok, frame = cap.read()
            if not ok:
                continue
            if fid < landmarks.shape[0]:
                lm = landmarks[fid]
                if np.isfinite(lm[:, :2]).all():
                    frame = skeleton.draw_pose(frame, lm, visibility_threshold=0.5)
            frames.append(panel(rep, frame))
        panels.append((rep, np.asarray(frames), colour, (tag, frames)))
    cap.release()

    total = max(len(panels[0][3][1]), len(panels[1][3][1]))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(args.out, fourcc, fps, (out_w, args.panel_h))
    if not writer.isOpened():
        print(f"无法创建输出视频：{args.out}")
        return 1

    # 累积式倍速：第 i 帧应写出的份数为 floor((i+1)/speed) − floor(i/speed)。
    # 直接取整（1/speed 四舍五入）会让 0.40 变成 0.50，累积式则长期精确。
    canvas = None
    for i in range(total):
        for rep, frames, colour, (tag, _) in panels:
            idx = min(i, len(frames) - 1)
            img = frames[idx].copy()
            annotate(img, rep, colour, tag)
            if tag == "BEST":
                canvas = img
            else:
                canvas = np.hstack([canvas, np.full((args.panel_h, 6, 3), 40, np.uint8), img])
        copies = int((i + 1) / speed) - int(i / speed)
        for _ in range(max(1, copies)):
            writer.write(canvas)
            written += 1
    writer.release()

    print(f"时间窗：最好 {rng_best[0]}~{rng_best[-1]} 帧，最差 {rng_worst[0]}~{rng_worst[-1]} 帧")
    print(f"裁剪框 {bw}x{bh}  →  单侧 {panel_w}x{args.panel_h}，输出 {out_w}x{args.panel_h}")
    print(f"倍速 {speed:.2f}（累积式，输出 {written} 帧 / {written / fps:.1f} s，"
          f"源 {total} 帧 / {total / fps:.1f} s）")
    print(f"输出：{args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
