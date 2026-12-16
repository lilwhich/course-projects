# -*- coding: utf-8 -*-
"""逐条验证 `demo_assets/` 演示素材：能否解码、MediaPipe 能否检出人体、
骨架能否绘制、三套已配置动作的计数/分段/评分，以及负样本是否误计数。

对每条素材跑的是与界面「单段分析」相同的链路：
    analysis.landmarks_from_video()  逐帧 MediaPipe 姿态 + 可用度
    analysis.analyse()               角度 -> 平滑 -> 双阈值计数 -> 分段评分
另用 src/skeleton.py 的 POSE_CONNECTIONS 统计每帧可见骨线数（骨架可绘制性）。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\check_demo_assets.py
    .venv\\Scripts\\python.exe tools\\check_demo_assets.py --only squat pushup

产物：
    demo_assets/validation.json  完整结果（含阈值、计次时刻、分段、各配置计数）
    demo_assets/validation.csv   逐条汇总表
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import analysis  # noqa: E402
import config as config_module  # noqa: E402
import skeleton  # noqa: E402

ASSET_ROOT = os.path.join(ROOT, "demo_assets")
MANIFEST = os.path.join(ASSET_ROOT, "manifest.json")
ACTS = ("squat", "pushup", "pullup")
PERSON_CATS = ("squat", "pushup", "crunch", "lunge", "idle", "other")
POSITIVE_CATS = ("squat", "pushup")
STATE_UP, STATE_DOWN = 1, 2


def edge_count(landmarks: np.ndarray, vis_min: float = 0.5) -> int:
    """一帧可绘制的骨线数：两端可见度 >= vis_min 且坐标有限。"""
    arr = np.asarray(landmarks, dtype=np.float64)
    vis = arr[:, 3]
    ok = (np.isfinite(vis) & (vis >= vis_min)
          & np.isfinite(arr[:, :2]).all(axis=1))
    return sum(1 for a, b, _ in skeleton.POSE_CONNECTIONS if ok[a] and ok[b])


def probe(path: str) -> dict:
    """用 OpenCV 读容器信息（预期帧数/帧率），与解码结果对照。"""
    cap = cv2.VideoCapture(path)
    info = {
        "opened": bool(cap.isOpened()),
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "fps": round(float(cap.get(cv2.CAP_PROP_FPS) or 0.0), 2),
        "reported_frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
    }
    cap.release()
    return info


def analyse_modes(landmarks, times, width, height, act_cfg, smooth_cfg):
    out = {}
    for adaptive in (False, True):
        info = analysis.analyse(landmarks, times, width, height, act_cfg,
                                None, adaptive)
        mirrored = np.asarray(info["smoothed"], dtype=float)
        rep = info["report"]
        scores = [float(r.score) for r in rep.reps if np.isfinite(r.score)]
        states = np.asarray(info["counted"].states, dtype=int)
        key = "adaptive" if adaptive else "fixed"
        out[key] = {
            "count": int(info["counted"].count),
            "segments": int(rep.count),
            "valid_reps": len(scores),
            "mean_score": round(float(np.mean(scores)), 1) if scores else None,
            "angle_min": round(float(np.nanmin(mirrored)), 1)
            if np.isfinite(mirrored).any() else None,
            "angle_max": round(float(np.nanmax(mirrored)), 1)
            if np.isfinite(mirrored).any() else None,
            "primary_angle": info["primary_angle"],
            "side": info["side"],
            "down_frames": int(np.sum(states == STATE_DOWN)),
            "down_ratio": round(float(np.mean(states == STATE_DOWN)), 3),
            "event_times_s": [round(float(ev.time_s), 2)
                              for ev in info["counted"].events],
        }
    return out


def check_one(asset: dict, pose_cfg: dict, act_cfgs: dict) -> dict:
    rel = asset["file"]
    path = os.path.join(ASSET_ROOT, rel.replace("/", os.sep))
    t0 = time.perf_counter()
    rec = {
        "file": rel, "category": asset["category"], "title": asset["title"],
        "platform": asset["platform"], "page_url": asset["page"],
        "author": asset["author"], "license": asset["license"],
        "expected_action": asset["expected_action"],
        "recommended": bool(asset.get("recommended", False)),
        "decoded": 0, "decode_ok": False, "det_frames": 0,
        "det_rate_pct": 0.0, "skeleton_frames": 0, "skeleton_frame_rate_pct": 0.0,
        "mean_edges": 0.0, "used_vis_mean": 0.0,
        "actions": {}, "status": "fail", "issues": [], "notes": asset.get("notes", ""),
    }
    if not os.path.isfile(path):
        rec["issues"].append("文件不存在")
        return rec

    meta = probe(path)
    rec.update({"library_width": meta["width"], "library_height": meta["height"],
                "fps": meta["fps"], "reported_frames": meta["reported_frames"]})

    loaded = analysis.landmarks_from_video(path, pose_cfg)
    if loaded is None:
        rec["issues"].append("解码失败")
        return rec
    times, landmarks, width, height = loaded
    rec["decoded"] = int(len(times))
    rec["duration_s"] = round(float(times[-1]) if len(times) else 0.0, 2)
    reported = max(1, int(meta["reported_frames"]))
    rec["decode_ok"] = (len(times) >= max(1, int(reported * 0.98)))
    if not rec["decode_ok"]:
        rec["issues"].append(
            f"解码帧数 {len(times)} 明显少于容器标称 {reported}")

    lm = np.asarray(landmarks)
    vis_any = np.isfinite(lm[:, :, 3])
    det = vis_any.any(axis=1)
    used = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28, 31, 32]
    used_vis = lm[:, used, 3]
    edges = np.array([edge_count(frame) for frame in lm], dtype=int)
    rec["det_frames"] = int(det.sum())
    rec["det_rate_pct"] = round(float(det.mean() * 100.0), 1)
    rec["skeleton_frames"] = int((edges > 0).sum())
    rec["skeleton_frame_rate_pct"] = round(
        float((edges > 0).mean() * 100.0), 1)
    rec["mean_edges"] = round(float(edges[det].mean()), 1) if det.any() else 0.0
    rec["used_vis_mean"] = round(float(np.nanmean(used_vis)), 2) \
        if np.isfinite(used_vis).any() else 0.0
    rec["visible_edges_total"] = int(len(skeleton.POSE_CONNECTIONS))

    for act in ACTS:
        rec["actions"][act] = analyse_modes(
            lm, times, width, height, act_cfgs[act], act_cfgs[act].get("smoothing", {}))

    # ---------------- 判定 ----------------
    cat = asset["category"]
    primary = act_cfgs[cat] if cat in POSITIVE_CATS else None
    if primary is not None:
        rec["primary_action"] = cat
        pv = rec["actions"][cat]["fixed"]
        rec["primary_count_fixed"] = pv["count"]
        rec["primary_count_adaptive"] = rec["actions"][cat]["adaptive"]["count"]
        rec["primary_segments"] = pv["segments"]
        rec["primary_valid_reps"] = pv["valid_reps"]
        rec["primary_mean_score"] = pv["mean_score"]
        rec["primary_angle"] = pv["primary_angle"]
        rec["primary_side"] = pv["side"]
        if pv["count"] <= 0:
            rec["issues"].append(f"{cat} 配置固定阈值计数为 0")
        if rec["det_rate_pct"] < 95.0:
            rec["issues"].append(f"检出率偏低 {rec['det_rate_pct']}%")
        if rec["skeleton_frame_rate_pct"] < 90.0:
            rec["issues"].append(
                f"可绘制骨架帧占比偏低 {rec['skeleton_frame_rate_pct']}%")
    else:
        rec["primary_action"] = "none"
        fixed = {a: rec["actions"][a]["fixed"]["count"] for a in ACTS}
        adap = {a: rec["actions"][a]["adaptive"]["count"] for a in ACTS}
        rec["fixed_counts"] = fixed
        rec["adaptive_counts"] = adap
        for a in ACTS:
            if fixed[a] > 0:
                rec["issues"].append(
                    f"固定阈值下 {a} 配置误计 {fixed[a]} 次")
            if adap[a] > 0:
                rec["issues"].append(
                    f"自适应阈值下 {a} 配置误计 {adap[a]} 次")

    if cat == "no_person":
        det_warn = 5.0
        if rec["det_rate_pct"] > det_warn:
            rec["issues"].append(
                f"无人画面误检出人体 {rec['det_frames']} 帧"
                f"（{rec['det_rate_pct']}%）")
        rec["status"] = "pass" if (rec["decode_ok"] and rec["det_rate_pct"] <= det_warn
                                   and not any(rec["fixed_counts"].values())
                                   and not any(rec["adaptive_counts"].values())) \
            else "warn"
    else:
        visual_ok = (rec["det_rate_pct"] >= 90.0
                     and rec["skeleton_frame_rate_pct"] >= 90.0)
        if not visual_ok:
            rec["issues"].append("人体检出或骨架可绘制性不足（<90%）")
        if cat in POSITIVE_CATS:
            ok = (rec["decode_ok"] and visual_ok
                  and rec.get("primary_count_fixed", 0) > 0)
            rec["status"] = "pass" if ok else "fail"
        else:
            counts = [rec["fixed_counts"][a] for a in ACTS]
            if not visual_ok:
                rec["status"] = "warn" if rec["det_rate_pct"] >= 50 else "fail"
            elif all(c == 0 for c in counts):
                rec["status"] = "pass"
            elif max(counts) <= 1:
                rec["status"] = "warn"
            else:
                rec["status"] = "fail"

    if rec["status"] == "pass" and any("误计" in s for s in rec["issues"]):
        rec["status"] = "warn"
    rec["seconds"] = round(time.perf_counter() - t0, 1)
    return rec


def write_outputs(results: list[dict]) -> None:
    out_json = os.path.join(ASSET_ROOT, "validation.json")
    payload = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tool": "tools/check_demo_assets.py",
        "pipeline": "MediaPipe Pose (configs/pose.json) -> analysis.analyse()",
        "note": "计数均为演示素材上的实测值，非人工点数真值；负样本类别按固定/自适应两种口径分别记录。",
        "results": results,
    }
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    cols = ["category", "file", "title", "platform", "author", "license",
            "page_url", "expected_action", "library_width", "library_height",
            "fps", "reported_frames", "decoded", "decode_ok", "duration_s",
            "det_rate_pct", "det_frames", "skeleton_frame_rate_pct",
            "mean_edges", "used_vis_mean", "status",
            "squat_fixed", "squat_adaptive", "squat_segments",
            "pushup_fixed", "pushup_adaptive", "pushup_segments",
            "pullup_fixed", "pullup_adaptive", "pullup_segments",
            "primary_count_fixed", "primary_count_adaptive",
            "primary_segments", "primary_valid_reps", "primary_mean_score",
            "issues", "notes"]
    out_csv = os.path.join(ASSET_ROOT, "validation.csv")
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols)
        writer.writeheader()
        for r in results:
            row = {k: r.get(k, "") for k in cols}
            for a in ACTS:
                row[f"{a}_fixed"] = r["actions"][a]["fixed"]["count"]
                row[f"{a}_adaptive"] = r["actions"][a]["adaptive"]["count"]
                row[f"{a}_segments"] = r["actions"][a]["fixed"]["segments"]
            row["issues"] = "；".join(r.get("issues", []))
            row["notes"] = r.get("notes", "")
            writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=None,
                        help="只验证指定类别目录，如 squat pushup")
    args = parser.parse_args()

    with open(MANIFEST, encoding="utf-8") as fh:
        manifest = json.load(fh)
    pose_cfg = config_module.load_pose_config()["pose"]
    act_cfgs = {a: config_module.load_json(
        os.path.join(ROOT, "configs", f"{a}.json")) for a in ACTS}

    results = []
    print(f"{'类别':9s}{'文件':44s}{'检出%':>6s}{'骨架%':>6s}"
          f"{'固定计数 S/P/Pl':>15s}{'自适应 S/P/Pl':>15s}  {'判定':4s}")
    print("-" * 112)
    for asset in manifest["assets"]:
        if args.only and asset["category"] not in args.only:
            continue
        rec = check_one(asset, pose_cfg, act_cfgs)
        results.append(rec)
        f = [rec["actions"][a]["fixed"]["count"] for a in ACTS]
        ad = [rec["actions"][a]["adaptive"]["count"] for a in ACTS]
        print(f"{rec['category']:9s}{rec['file']:44s}"
              f"{rec['det_rate_pct']:6.1f}{rec['skeleton_frame_rate_pct']:6.1f}"
              f"{f[0]:>5d}/{f[1]}/{f[2]:<7d}"
              f"{ad[0]:>5d}/{ad[1]}/{ad[2]:<7d}  {rec['status']}", flush=True)
    write_outputs(results)
    passed = sum(1 for r in results if r["status"] == "pass")
    warned = sum(1 for r in results if r["status"] == "warn")
    failed = sum(1 for r in results if r["status"] == "fail")
    print("-" * 112)
    print(f"共 {len(results)} 条：pass {passed} / warn {warned} / fail {failed}；"
          f"结果已写入 demo_assets/validation.json 与 validation.csv")


if __name__ == "__main__":
    main()
