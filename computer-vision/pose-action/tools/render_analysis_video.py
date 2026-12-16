"""成片渲染：把骨架、实时角度、动作状态、**累计次数统计**与逐次评分烧录进视频。

与 tools/verify_stage2.py 的区别：verify_stage2 只叠加骨架与帧号；本工具在
其之上再叠加分析结果——实时主测角、屈伸状态、动作方向、已计次数／总次数、
当前单次得分、累计均分、等级，以及底部一条按等级着色的动作时间轴。

分析结果来自 tools/verify_stage6.py 的 analyse()，不重复实现一遍链路逻辑，
避免两处漂移。

两遍处理：先由关键点缓存（或现算）得出全段分析结果，再逐帧绘制。
输出帧率与源一致，逐帧一一对应，不做抽帧也不做补帧。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\render_analysis_video.py \\
        --video data/raw/pullup_self_1.mp4 --config configs/pullup.json --adaptive \\
        --cache data/processed/sample/landmarks_cache \\
        --out data/processed/self/pullup_self_1_analysis.mp4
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

GRADE_BGR = {
    "good": (67, 128, 11),
    "fair": (232, 115, 26),
    "marginal": (0, 171, 249),
    "poor": (37, 48, 217),
    "na": (166, 160, 154),
}
# 画面文字一律 ASCII——OpenCV 内置字体不含中文字形（项目铁律）。
GRADE_TAG = {"good": "GOOD", "fair": "FAIR", "marginal": "PASS", "poor": "POOR", "na": "N/A"}
TEXT = (245, 245, 245)
DIM = (170, 170, 170)
ACCENT = (0, 230, 255)   # BGR：黄

# 主测角的顶点关键点，用于把角度值画在关节旁
VERTEX = {"knee": 25, "hip": 23, "ankle": 27, "elbow": 13, "body": 23, "wrist": 15}


def _blend_panel(frame: np.ndarray, x: int, y: int, w: int, h: int,
                 color=(24, 24, 24), alpha=0.62) -> None:
    """半透明底衬，保证白字在任何画面上都可读。"""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(frame.shape[1], x + w), min(frame.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    roi = frame[y0:y1, x0:x1]
    roi[:] = cv2.addWeighted(roi, 1.0 - alpha, np.full_like(roi, color), alpha, 0.0)


def _text(frame, s, org, scale=0.56, color=TEXT, thick=1):
    cv2.putText(frame, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 3, cv2.LINE_AA)
    cv2.putText(frame, s, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def _phase_label(angle: float, prev: float, down_thr: float, up_thr: float) -> tuple[str, str]:
    """由主测角与阈值给出「关节状态」与「运动方向」，两个标签都与动作无关。"""
    if not np.isfinite(angle):
        return "LOST", "--"
    if angle < down_thr:
        state = "FLEXED"
    elif angle > up_thr:
        state = "EXTENDED"
    else:
        state = "MOVING"
    if not np.isfinite(prev):
        motion = "--"
    elif angle - prev > 0.8:
        motion = "EXTENDING ^"
    elif prev - angle > 0.8:
        motion = "FLEXING v"
    else:
        motion = "HOLD"
    return state, motion


# ---------------------------------------------------------------- 角度曲线小窗


def build_curve_base(info: dict, down_thr: float, up_thr: float,
                     size: tuple[int, int]) -> tuple[np.ndarray, dict]:
    """预渲染角度曲线小窗的静态部分，返回 (底图, 坐标映射参数)。

    静态部分只在渲染前算一次；逐帧只需在副本上画游标与当前值圆点。
    """
    w, h = size
    canvas = np.full((h, w, 3), 22, dtype=np.uint8)
    if w < 40 or h < 40:
        return canvas, {}

    times = np.asarray(info["times"], dtype=np.float64)
    smoothed = np.asarray(info["smoothed"], dtype=np.float64)
    if times.size < 2:
        return canvas, {}
    pad_l, pad_r, pad_t, pad_b = 6, 6, 16, 14
    plot_w = max(1, w - pad_l - pad_r)
    plot_h = max(1, h - pad_t - pad_b)
    t0, t1 = float(times[0]), float(times[-1])
    finite = smoothed[np.isfinite(smoothed)]
    if not finite.size:
        return canvas, {}
    lo = min(float(finite.min()), down_thr) - 12.0
    hi = max(float(finite.max()), up_thr) + 12.0
    span = max(1e-6, hi - lo)

    def to_px(t: float, a: float) -> tuple[int, int]:
        x = pad_l + int(round(plot_w * (t - t0) / max(1e-6, t1 - t0)))
        y = pad_t + int(round(plot_h * (1.0 - (a - lo) / span)))
        return x, y

    # 分段着色（按等级）
    report = info["report"]
    for rep in report.reps:
        x0, _ = to_px(rep.start_time, lo)
        x1, _ = to_px(rep.end_time, lo)
        col = GRADE_BGR.get(rep.grade, GRADE_BGR["na"])
        cv2.rectangle(canvas, (x0, pad_t), (max(x1, x0 + 1), pad_t + plot_h), col, -1)
    # 曲线在色带之上叠加，避免被分段底色盖住
    overlay = canvas.copy()
    for key, colour, dash in ((up_thr, (60, 60, 220), None), (down_thr, (220, 130, 40), None)):
        _, y = to_px(t0, key)
        cv2.line(overlay, (pad_l, y), (pad_l + plot_w, y), colour, 1, cv2.LINE_AA)
    pts = [to_px(float(t), float(a)) for t, a in zip(times, smoothed) if np.isfinite(a)]
    for p, q in zip(pts[:-1], pts[1:]):
        cv2.line(overlay, p, q, (245, 245, 245), 2, cv2.LINE_AA)
    canvas = cv2.addWeighted(overlay, 0.86, canvas, 0.14, 0.0)
    # 文字与阈值标注
    cv2.rectangle(canvas, (0, 0), (w, pad_t - 2), (34, 34, 34), -1)
    _text(canvas, f"{info['primary_angle']} vs time", (pad_l, pad_t - 4), 0.4)
    _, y_up = to_px(t0, up_thr)
    _, y_dn = to_px(t0, down_thr)
    _text(canvas, f"{up_thr:.0f}", (pad_l + plot_w - 26, min(h - 2, y_up + 11)), 0.36, (120, 160, 255))
    _text(canvas, f"{down_thr:.0f}", (pad_l + plot_w - 26, max(11, y_dn - 3)), 0.36, (255, 190, 120))
    _text(canvas, f"{t1:.0f}s", (pad_l + plot_w - 24, h - 2), 0.36, DIM)
    return canvas, {"to_px": to_px, "times": times, "smoothed": smoothed, "size": size}


def render(video: str, out_path: str, action_config: dict, info: dict,
           summary_card_s: float = 2.6, with_curve: bool = True) -> dict:
    report = info["report"]
    counter_config = info["counter_config"]
    down_thr = float(counter_config.get("down_threshold", 110.0))
    up_thr = float(counter_config.get("up_threshold", 150.0))
    smoothed = info["smoothed"]
    times = info["times"]
    primary = info["primary_angle"]
    # 画面文字一律 ASCII：显示名是中文（深蹲/俯卧撑/引体向上），OpenCV 渲染不了，
    # 故面板与尾卡改用它下面的 ASCII 动作键。
    display = str(action_config.get("exercise", primary)).upper()
    caliber = str(counter_config.get("count_on", "bottom"))

    # 计次事件时刻：按所选口径取 counter 的事件，用于逐帧累计计数
    event_times = np.asarray(list(info["counted"].times), dtype=np.float64)
    total_reps = len(event_times)

    # 每次动作的评分（分段顺序与计次顺序对齐：分段比计次多的那段是 start_unobserved）
    reps = report.reps
    rep_scores = [(r.index, r.bottom_time, r.score, r.grade, r.flags) for r in reps]

    # 被最短停留约束驳回的候选：其时刻附近的分段不计入等级统计，并在时间轴上单列。
    # 分段由状态序列切出，不感知计数的驳回，故此处按时刻就近匹配。
    rejected_times = [e.time_s for e in list(getattr(info["counted"], "rejected", []))]
    REJECT_MATCH_S = 0.25

    def is_rejected(bottom_time: float) -> bool:
        if not np.isfinite(bottom_time):
            return False
        return any(abs(bottom_time - rt) <= REJECT_MATCH_S for rt in rejected_times)

    rejected_flags = [is_rejected(r[1]) for r in rep_scores]

    source = FileVideoSource(video)
    source.open()
    fps, width, height = source.fps, source.width, source.height
    total_frames = source.frame_count or len(times)

    writer = None
    frames = 0
    scale = max(0.45, min(0.95, width / 720.0 * 0.56))
    panel_w = int(width * 0.60)
    line_h = int(30 * scale / 0.56 * 0.9)

    # 角度曲线小窗：右上角，宽度取画面的 37%，静态部分预渲染一次
    curve_size = (int(width * 0.37), int(width * 0.37 * 0.62))
    curve_base, curve_map = (build_curve_base(info, down_thr, up_thr, curve_size)
                             if with_curve else (None, {}))
    curve_origin = (width - curve_size[0] - 8, 8)

    try:
        while True:
            ok, frame = source.read()
            if not ok or frame is None:
                break
            idx = frames
            if idx >= times.size:
                break
            t = float(times[idx])
            angle = float(smoothed[idx])
            prev = float(smoothed[idx - 1]) if idx > 0 else float("nan")

            done = int(np.searchsorted(event_times, t, side="right")) if total_reps else 0
            # 已完成的单次评分（分段中取 bottom_time <= t 的），连同「是否被驳回」一起带出
            finished = [(r, rejected_flags[i]) for i, r in enumerate(rep_scores)
                        if np.isfinite(r[1]) and r[1] <= t]
            last_score = finished[-1][0][2] if finished else float("nan")
            last_grade = finished[-1][0][3] if finished else ""
            last_rejected = finished[-1][1] if finished else False
            valid_scores = [r[2] for r, rej in finished if np.isfinite(r[2]) and not rej]
            avg = float(np.mean(valid_scores)) if valid_scores else float("nan")

            state, motion = _phase_label(angle, prev, down_thr, up_thr)

            # ---- 骨架
            blank = np.full((skeleton.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
            cache_idx = idx
            landmarks = None
            if "landmarks" in info and cache_idx < info["landmarks"].shape[0]:
                landmarks = info["landmarks"][cache_idx]
            if landmarks is not None and np.isfinite(landmarks[:, :2]).all():
                frame = skeleton.draw_pose(frame, landmarks, visibility_threshold=0.5)

            # ---- 关节旁角度标注
            if landmarks is not None and primary in VERTEX and np.isfinite(angle):
                vi = VERTEX[primary]
                if np.isfinite(landmarks[vi, :2]).all():
                    px = int(landmarks[vi, 0] * width)
                    py = int(landmarks[vi, 1] * height)
                    _text(frame, f"{angle:.0f}", (px + 10, py - 8), scale * 1.15, ACCENT, 2)

            # ---- HUD 面板（11 行：含「已驳回」一行，无驳回时留空不显）
            _blend_panel(frame, 0, 0, panel_w, int(11 * line_h + 18 * scale), alpha=0.66)
            y = int(30 * scale)
            x = int(14 * scale)
            _text(frame, f"EXERCISE  {display.upper()}", (x, y), scale * 1.05, ACCENT, 2)

            y += line_h
            _text(frame, f"COUNT     {done} / {total_reps}", (x, y), scale * 1.25, TEXT, 2)
            y += line_h
            _text(frame, f"ANGLE     {angle:6.1f} deg   (thr {down_thr:.0f}/{up_thr:.0f})",
                  (x, y), scale)
            y += line_h
            _text(frame, f"STATE     {state}   {motion}", (x, y), scale)
            y += line_h
            score_txt = f"{last_score:.0f}  {GRADE_TAG.get(last_grade, '')}" \
                if np.isfinite(last_score) else "--"
            if last_rejected:
                score_txt += "  REJECTED"
            _text(frame, f"LAST REP  {score_txt}", (x, y), scale,
                  (120, 120, 255) if last_rejected else TEXT)
            y += line_h
            avg_txt = f"{avg:.1f}" if np.isfinite(avg) else "--"
            grades = {}
            for r, rej in zip(rep_scores, rejected_flags):
                if rej or not np.isfinite(r[1]) or r[1] > t:
                    continue
                grades[r[3]] = grades.get(r[3], 0) + 1
            _text(frame, f"AVG SCORE {avg_txt}   reps scored {len(valid_scores)}", (x, y), scale)
            y += line_h
            band = "  ".join(f"{GRADE_TAG[k]}:{grades.get(k, 0)}"
                             for k in ("good", "fair", "marginal", "poor") if grades.get(k, 0))
            _text(frame, f"GRADES    {band or '--'}", (x, y), scale)
            y += line_h
            if any(rejected_flags):
                _text(frame, f"REJECTED  {sum(1 for f in rejected_flags if f)}"
                            f"   (dwell < {float(counter_config.get('min_low_dwell_s', 0.0)):.2f}s)",
                      (x, y), scale, (120, 120, 255))
            y += line_h
            _text(frame, f"thr mode  {'adaptive' if info.get('thresholds') is not None else 'fixed'}"
                        f"   caliber {caliber}", (x, y), scale, DIM)
            y += line_h
            _text(frame, f"t {t:6.2f}s   frame {idx}/{total_frames}", (x, y), scale, DIM)

            # ---- 角度曲线小窗（游标随播放前进）
            if curve_base is not None and curve_map:
                inset = curve_base.copy()
                to_px = curve_map["to_px"]
                cx, _ = to_px(t, 0.0)
                cv2.line(inset, (cx, 14), (cx, inset.shape[0] - 14), (255, 255, 255), 1, cv2.LINE_AA)
                if np.isfinite(angle):
                    px, py = to_px(t, angle)
                    cv2.circle(inset, (px, py), 4, (0, 230, 255), -1, cv2.LINE_AA)
                ox, oy = curve_origin
                ih, iw = inset.shape[:2]
                if oy + ih <= frame.shape[0] and ox + iw <= frame.shape[1]:
                    frame[oy:oy + ih, ox:ox + iw] = inset

            # ---- 底部时间轴：每段按等级着色
            bar_y = height - int(24 * scale)
            bar_h = int(9 * scale)
            cv2.rectangle(frame, (0, bar_y), (width, bar_y + bar_h), (40, 40, 40), -1)
            dur = float(times[-1]) if times.size else 1.0
            for rep, rej in zip(reps, rejected_flags):
                col = (90, 90, 90) if rej else GRADE_BGR.get(rep.grade, GRADE_BGR["na"])
                x0 = int(width * max(0.0, rep.start_time) / dur)
                x1 = int(width * min(dur, rep.end_time) / dur)
                cv2.rectangle(frame, (x0, bar_y), (max(x1, x0 + 2), bar_y + bar_h), col, -1)
                label = "x" if rej else (f"{rep.score:.0f}" if np.isfinite(rep.score) else "")
                if label and x1 - x0 > 16:
                    cv2.putText(frame, label, (x0 + 3, bar_y - 4),
                                cv2.FONT_HERSHEY_SIMPLEX, scale * 0.62, (0, 0, 0), 3, cv2.LINE_AA)
                    cv2.putText(frame, label, (x0 + 3, bar_y - 4),
                                cv2.FONT_HERSHEY_SIMPLEX, scale * 0.62,
                                (200, 200, 200) if rej else TEXT, 1, cv2.LINE_AA)
            ph = int(width * t / dur)
            cv2.line(frame, (ph, bar_y - int(16 * scale)), (ph, bar_y + bar_h + 2),
                     (255, 255, 255), 2, cv2.LINE_AA)

            if writer is None:
                os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                writer = cv2.VideoWriter(out_path, fourcc, fps, (width, height))
                if not writer.isOpened():
                    raise RuntimeError(f"无法创建输出视频：{out_path}")
            writer.write(frame)
            frames += 1
    finally:
        source.release()

    # ---- 尾卡：汇总画面
    if summary_card_s > 0:
        card_frames = max(1, int(summary_card_s * fps))
        card = np.full((height, width, 3), 26, dtype=np.uint8)
        _blend_panel(card, 0, 0, width, height, color=(26, 26, 26), alpha=1.0)
        s = report.summary()
        pkeys = report.primary_keys()
        key = pkeys.get("min")
        depths = [r.values.get(key, float("nan")) for r in report.valid_reps]
        depths = [d for d in depths if np.isfinite(d)]
        # 等级分布与均分只统计未被驳回的分段（与画面上的一致）
        kept = [(r, rej) for r, rej in zip(rep_scores, rejected_flags) if not rej]
        kept_scores = [r[2] for r, _ in kept if np.isfinite(r[2])]
        card_grades: dict[str, int] = {}
        for r, _ in kept:
            card_grades[r[3]] = card_grades.get(r[3], 0) + 1
        n_rejected = sum(1 for f in rejected_flags if f)
        lines = [
            (f"{display}  SUMMARY", ACCENT, 1.5),
            (f"counted reps     {total_reps}", TEXT, 1.35),
            (f"segmented reps   {s['reps']}   (valid {s['valid']}, flagged {s['flagged']})", TEXT, 1.0),
            (f"rejected by dwell {n_rejected}"
             f"   (< {float(counter_config.get('min_low_dwell_s', 0.0)):.2f}s)", 
             (120, 120, 255) if n_rejected else DIM, 1.0),
            (f"mean rep score   {np.mean(kept_scores):.1f} (kept)"
             f"  /  {s['mean_score']:.1f} (all segs)" if kept_scores and np.isfinite(s["mean_score"])
             else "mean rep score   --", TEXT, 1.35),
            (f"score range      {min(kept_scores, default=float('nan')):.1f}"
             f" ~ {max(kept_scores, default=float('nan')):.1f}", TEXT, 1.0),
            (f"grades           " + "  ".join(
                f"{GRADE_TAG[k]} {v}" for k, v in
                sorted(card_grades.items(), key=lambda kv: ["good", "fair", "marginal", "poor", "na"].index(kv[0]))
                if v) if card_grades else "grades           --", TEXT, 1.0),
            (f"mean {str(key).replace('_deg', '')}   {np.mean(depths):.1f} deg" if depths else
             f"mean {key}   --", TEXT, 1.0),
            (f"scored metrics   " + " + ".join(report.effective_weights), TEXT, 1.0),
            (f"threshold mode   {'adaptive' if info.get('thresholds') is not None else 'fixed'}"
             f"   caliber {caliber}", DIM, 0.95),
        ]
        yy = int(height * 0.14)
        for txt, col, sc in lines:
            _text(card, txt, (int(width * 0.07), yy), scale * sc,
                  col, 2 if sc >= 1.3 else 1)
            yy += int(line_h * (1.25 if sc >= 1.3 else 1.0))
        if writer is not None:
            for _ in range(card_frames):
                writer.write(card)

    if writer is not None:
        writer.release()
    return {"out_video": out_path, "frames": frames, "card_frames":
            int(summary_card_s * fps) if summary_card_s > 0 else 0}


def main() -> int:
    parser = argparse.ArgumentParser(description="成片渲染：带次数统计的分析视频")
    parser.add_argument("--video", required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--cache", default=None, help="关键点缓存目录（命中则跳过推理）")
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--depth-mode", choices=["absolute", "rom"], default=None)
    parser.add_argument("--summary-card", type=float, default=2.6, help="尾卡时长（秒），0 为不生成")
    parser.add_argument("--no-curve", action="store_true", help="不叠加角度曲线小窗")
    args = parser.parse_args()

    action_config = config_module.load_json(args.config)
    pose_config = config_module.load_pose_config()["pose"]

    cached = stage6.load_cached(args.video, args.cache) if args.cache else None
    if cached is not None:
        times, landmarks, width, height = cached
        print(f"读缓存：{os.path.basename(args.video)}  {landmarks.shape[0]} 帧")
    else:
        print(f"端到端推理：{args.video}")
        times, landmarks, width, height = stage6.landmarks_from_video(args.video, pose_config)

    info = stage6.analyse(landmarks, times, width, height, action_config,
                          args.depth_mode, args.adaptive)
    info["landmarks"] = landmarks
    result = render(args.video, args.out, action_config, info, args.summary_card,
                    with_curve=not args.no_curve)
    print(f"计数 {info['report'].counter_count} 次   分段 {len(info['report'].reps)}   "
          f"平均分 {info['report'].mean_score:.1f}")
    print(f"输出：{result['out_video']}"
          f"（{result['frames']} 帧 + 尾卡 {result['card_frames']} 帧）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
