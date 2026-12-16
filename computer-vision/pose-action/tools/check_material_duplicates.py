"""素材重复件核查。

用途：素材目录里常见 `X.mov` 与 `X(flipped).mov` 成对出现。不能仅凭
文件名的 (flipped) 后缀就判定为重复件——若原件不在素材中，则该 flipped
文件是这段内容的唯一版本，删掉即丢失素材。

做法：把疑似原件的帧水平翻转后与 flipped 文件逐帧比对平均像素差。
差接近 0 的才是真镜像重复件。输出：
    <out-dir>/manifest.csv   全部素材的元数据与保留判定
    <out-dir>/exclude.txt    应排除的基名清单（供 --exclude 使用）

本工具只读素材，只写清单文件，不删除任何素材。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\check_material_duplicates.py \\
        --input data/raw_multi/pushup --out-dir data/processed/pushup
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import re
import sys

os.environ.setdefault("GLOG_minloglevel", "2")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

FLIPPED = re.compile(r"\(flipped\)")
# 平均像素差阈值。真镜像重复件实测在 1 以内，非镜像内容通常在数十以上。
MIRROR_TOLERANCE = 3.0
SAMPLES = 8


def collect(directory: str) -> list:
    found = glob.glob(os.path.join(directory, "*.mp4")) + \
        glob.glob(os.path.join(directory, "*.mov"))
    return sorted(found)


def probe(path: str) -> dict:
    cap = cv2.VideoCapture(path)
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return {
        "frames": frames, "fps": round(fps, 3), "width": width, "height": height,
        "duration_s": round(frames / fps, 2) if fps > 0 else "",
    }


def mirror_difference(flipped_path: str, plain_path: str) -> float:
    """原件逐帧水平翻转后与 flipped 文件的平均像素差。"""
    cap = cv2.VideoCapture(plain_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    idx = list(range(0, max(total, 1), max(1, total // SAMPLES)))[:SAMPLES]

    def grab(path: str) -> list:
        cap = cv2.VideoCapture(path)
        out = []
        for i in idx:
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, frame = cap.read()
            out.append(frame if ok else None)
        cap.release()
        return out

    a_list, b_list = grab(flipped_path), grab(plain_path)
    diffs = []
    for a, b in zip(a_list, b_list):
        if a is None or b is None:
            continue
        b_flip = cv2.flip(b, 1)
        if b_flip.shape != a.shape:
            continue
        diffs.append(float(np.mean(np.abs(a.astype(np.int16) - b_flip.astype(np.int16)))))
    return float(np.mean(diffs)) if diffs else float("nan")


def main() -> int:
    parser = argparse.ArgumentParser(description="素材重复件核查")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--tolerance", type=float, default=MIRROR_TOLERANCE)
    args = parser.parse_args()

    files = collect(args.input)
    if not files:
        print(f"未找到素材：{args.input}")
        return 1

    # 按基名分组，flipped 后缀去掉后同名者视为疑似原件的对应文件
    groups: dict = {}
    for path in files:
        stem = os.path.splitext(os.path.basename(path))[0]
        base = FLIPPED.sub("", stem).strip()
        groups.setdefault(base, []).append((stem, path, bool(FLIPPED.search(stem))))

    rows = []
    excludes = []
    print(f"{'基名':20s}{'文件':30s}{'帧数':>7s}{'时长':>8s}  判定")
    print("-" * 100)
    for base, group in sorted(groups.items()):
        flipped = [g for g in group if g[2]]
        plain = [g for g in group if not g[2]]
        verdict = {stem: ("保留", "唯一版本") for stem, _, _ in group}
        if flipped and plain:
            f_stem, f_path, _ = flipped[0]
            p_stem, p_path, _ = plain[0]
            diff = mirror_difference(f_path, p_path)
            if np.isfinite(diff) and diff < args.tolerance:
                verdict[f_stem] = ("排除", f"与 {p_stem} 的水平镜像重复件（像素差 {diff:.2f}）")
            else:
                verdict[f_stem] = ("保留", f"与 {p_stem} 非镜像关系（像素差 {diff:.2f}）")
            for stem, _, _ in group:
                if stem == f_stem:
                    continue
                verdict[stem] = ("保留", "原件")
        for stem, path, is_flipped in sorted(group, key=lambda g: g[0]):
            info = probe(path)
            keep, reason = verdict[stem]
            if keep == "排除":
                excludes.append(stem)
            rows.append({
                "file": os.path.basename(path), "base": base,
                "flipped": int(is_flipped), **info,
                "keep": int(keep == "保留"), "reason": reason,
            })
            print(f"{base:20s}{os.path.basename(path):30s}{info['frames']:>7d}"
                  f"{info['duration_s']:>7.1f}s  {keep}（{reason}）")

    os.makedirs(args.out_dir, exist_ok=True)
    manifest = os.path.join(args.out_dir, "manifest.csv")
    with open(manifest, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    exclude_path = os.path.join(args.out_dir, "exclude.txt")
    with open(exclude_path, "w", encoding="utf-8") as fh:
        fh.write("# 素材重复件排除清单，每行一个文件基名（不含扩展名）。\n")
        fh.write("# 由 tools/check_material_duplicates.py 生成，仅用于跳过，不删除素材。\n")
        for stem in excludes:
            fh.write(f"{stem}\n")

    total_frames = sum(r["frames"] for r in rows)
    kept = [r for r in rows if r["keep"]]
    print("-" * 100)
    print(f"素材 {len(rows)} 段，判定排除 {len(excludes)} 段，保留 {len(kept)} 段")
    print(f"合计 {total_frames} 帧；保留部分 {sum(r['frames'] for r in kept)} 帧")
    print(f"输出：\n  清单 {manifest}\n  排除清单 {exclude_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
