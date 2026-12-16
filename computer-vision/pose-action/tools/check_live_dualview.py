# -*- coding: utf-8 -*-
"""实时双视图自检：真实视频/摄像头跑一遍，验证同步、暂停、空态、切换与截图。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\check_live_dualview.py
    .venv\\Scripts\\python.exe tools\\check_live_dualview.py --skip-camera

产物：
    docs/figures/dualview_running.png   运行中（视频模式）
    docs/figures/dualview_paused.png    暂停
    docs/figures/dualview_no_body.png   无人体空态
"""
from __future__ import annotations

import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import argparse

import cv2
import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import config as config_module  # noqa: E402
from gui.live_worker import LiveWorker  # noqa: E402
from gui.pose_views import SkeletonCanvas  # noqa: E402
from pose_estimator import PoseEstimator  # noqa: E402

SQUAT_VIDEO = os.path.join(ROOT, "lilwhich-MPFIT-squat-self-02.mp4")
ALT_VIDEO = os.path.join(ROOT, "data", "raw", "lilwhich-MPFIT-squat-pub-01.mp4")
SHOT_DIR = os.path.join(ROOT, "docs", "figures")


def add_cjk_fonts() -> None:
    """离屏渲染默认没有任何字体族，手动注册系统字体，截图里中文才不是方块。"""
    from PySide6.QtGui import QFontDatabase

    win = os.environ.get("WINDIR", r"C://Windows")
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf"):
        path = os.path.join(win, "Fonts", name)
        if os.path.isfile(path):
            QFontDatabase.addApplicationFont(path)


def pump(app, seconds: float) -> None:
    """跑事件循环并等一段时间（不阻塞 Qt 信号）。"""
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.005)


def wait_for(app, predicate, timeout: float = 10.0) -> bool:
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    app.processEvents()
    return bool(predicate())


def qimage_rgb(image: QImage) -> np.ndarray:
    img = image.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8)
    return buf.reshape(h, bpl)[:, : w * 3].reshape(h, w, 3).copy()


def non_bg_ratio(widget) -> tuple[int, float]:
    """抓 widget 的渲染结果，统计与画布底色不同的像素占比。"""
    pix = widget.grab()
    arr = qimage_rgb(pix.toImage())
    bg = np.array([7, 12, 17], dtype=np.int16)
    diff = np.abs(arr.astype(np.int16) - bg).sum(axis=2)
    count = int((diff > 30).sum())
    return count, count / float(arr.shape[0] * arr.shape[1])


def make_blank_video(path: str, frames: int = 18, size=(640, 480)) -> None:
    """生成一段没有人体的灰底视频，用于无人体空态测试。"""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(path, fourcc, 25.0, size)
    for i in range(frames):
        frame = np.full((size[1], size[0], 3), 60, dtype=np.uint8)
        cv2.rectangle(frame, (60, 60), (580, 420), (90, 90, 90), 2)
        cv2.putText(frame, f"NO PERSON TEST {i}", (120, 250),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (150, 150, 150), 2)
        writer.write(frame)
    writer.release()


def check_frame_sync(app, video_path: str, pose_cfg: dict, act_cfg: dict,
                     n: int = 30) -> dict:
    """独立验证：发出的 QImage 与 landmarks 是否对应同一源帧、同一份推理。"""
    worker = LiveWorker("video", video_path, act_cfg, pose_cfg,
                        adaptive=False, record_path="")
    got: list[tuple[QImage, object]] = []
    worker.frame_ready.connect(lambda img, st: got.append((img, st)))
    worker.start()
    ok = wait_for(app, lambda: len(got) >= n, timeout=12.0)
    worker.stop()
    wait_for(app, lambda: worker.isFinished(), timeout=8.0)

    if not ok:
        raise RuntimeError(f"帧同步测试只收到 {len(got)} 帧")

    want = {int(st.index) for _, st in got}

    # 重新顺序读源视频，取回同样帧号的原图，同时跑一遍独立的姿态推理
    cap = cv2.VideoCapture(video_path)
    estimator = PoseEstimator.from_config(pose_cfg)
    frames: dict[int, np.ndarray] = {}
    expected: dict[int, np.ndarray | None] = {}
    index = 0
    last_want = max(want)
    while index <= last_want:
        ok_read, frame = cap.read()
        if not ok_read or frame is None:
            break
        lm = estimator.process(frame)
        if index in want:
            frames[index] = frame.copy()
            expected[index] = None if lm is None else np.asarray(lm).copy()
        index += 1
    cap.release()
    estimator.close()

    pixel_bad = 0
    lm_max_diff = 0.0
    lm_mismatch = 0
    for image, state in got:
        idx = int(state.index)
        src = frames.get(idx)
        if src is None:
            raise RuntimeError(f"源视频缺少第 {idx} 帧")
        rgb = qimage_rgb(image)
        orig = cv2.cvtColor(src, cv2.COLOR_BGR2RGB)
        if rgb.shape != orig.shape or not np.array_equal(rgb, orig):
            pixel_bad += 1
        exp = expected.get(idx)
        if exp is None:
            if state.landmarks is not None:
                lm_mismatch += 1
        elif state.landmarks is None:
            lm_mismatch += 1
        else:
            diff = float(np.max(np.abs(
                np.asarray(state.landmarks, dtype=np.float64) - exp.astype(np.float64)
            )))
            lm_max_diff = max(lm_max_diff, diff)
            if diff > 1e-3:
                lm_mismatch += 1

    detached = sum(1 for _, st in got if st.width <= 0 or st.height <= 0)
    result = {
        "frames": len(got),
        "pixel_bad": pixel_bad,
        "lm_max_diff": lm_max_diff,
        "lm_mismatch": lm_mismatch,
        "detached": detached,
    }
    print(f"[帧同步] {len(got)} 帧：左图与源帧像素不一致 {pixel_bad} 帧；"
          f"landmarks 与独立推理最大差 {lm_max_diff:.2e}；不一致 {lm_mismatch} 帧；"
          f"缺尺寸 {detached} 帧")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-camera", action="store_true")
    parser.add_argument("--skip-sync", action="store_true")
    args = parser.parse_args()

    video = SQUAT_VIDEO
    if not os.path.isfile(video):
        raise SystemExit(f"缺少测试视频：{video}")
    os.makedirs(SHOT_DIR, exist_ok=True)

    app = QApplication.instance() or QApplication([])
    add_cjk_fonts()
    from gui.main_window import MainWindow

    window = MainWindow(ROOT)
    window.resize(1480, 920)
    window.show()
    pump(app, 0.3)
    window._goto(1)             # 实时分析页
    page = window.live_page
    pump(app, 0.2)
    # 测试期间不往正式 records.db 写记录：换成桩，只校验调用入口仍被触发
    saved_calls: list[tuple] = []
    page._save_record = lambda *a, **k: saved_calls.append(a)

    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {name}" + (f"  {detail}" if detail else ""))
        if not ok:
            failures.append(name)

    # ---------------- T1 视频模式（真实素材）
    page.source_combo.setCurrentIndex(page.source_combo.findData("video"))
    page.load_video(video)
    index = page.exercise_combo.findText("深蹲")
    if index >= 0:
        page.exercise_combo.setCurrentIndex(index)
    page.record_check.setChecked(False)
    page._start()

    collected: list[tuple[QImage, object]] = []
    page.worker.frame_ready.connect(lambda img, st: collected.append((img.copy(), st)))

    ok = wait_for(
        app,
        lambda: (page.info_values["当前识别状态"].text() == "动作中"
                 and page.info_values["完成次数"].text() not in ("0", "—")),
        timeout=15.0,
    )
    pump(app, 0.1)
    check("视频模式运行：原始画面已显示", page.view.has_image,
          f"帧尺寸 {page._last_image.width()}x{page._last_image.height()}")
    check("视频模式运行：右侧骨架由关键点驱动", page.skeleton.has_pose,
          f"keypoints={None if page.skeleton._pose is None else page.skeleton._pose.shape}")
    check("视频模式运行：动作名称已显示",
          page.info_values["动作名称"].text() == page.exercise_combo.currentText(),
          page.info_values["动作名称"].text())
    check("视频模式运行：置信度为有效百分比",
          page.info_values["识别置信度"].text().endswith("%"),
          page.info_values["识别置信度"].text())
    check("视频模式运行：运行中可暂停", page.pause_button.isEnabled())

    ratio = non_bg_ratio(page.skeleton)[1]
    check("右侧骨骼画布确有非背景像素（真实绘制）", ratio > 0.01,
          f"非背景占比 {ratio * 100:.2f}%")

    # 左图与右骨架来自同一帧：对比最近一次信号
    if collected:
        img, state = collected[-1]
        same_img = np.array_equal(qimage_rgb(img),
                                  qimage_rgb(page.view._image)) if page._last_image is not None else False
        same_pose = (state.landmarks is None and page.skeleton._pose is None) or (
            state.landmarks is not None and page.skeleton._pose is not None
            and np.allclose(state.landmarks, page.skeleton._pose))
        check("同一帧：左图 = 信号 QImage，右骨架 = 同帧 landmarks",
              same_img and same_pose)

    window.grab().save(os.path.join(SHOT_DIR, "dualview_running.png"))
    print(f"  截图：docs/figures/dualview_running.png（状态={page.info_values['当前识别状态'].text()}，"
          f"计数={page.info_values['完成次数'].text()}）")

    # ---------------- T2 暂停 / 继续
    page.pause_button.click()
    pump(app, 0.35)
    idx0 = page._last_index
    frozen = None if page.skeleton._pose is None else page.skeleton._pose.copy()
    pump(app, 0.7)
    check("暂停：按钮变为继续", page.pause_button.text() == "继续")
    check("暂停：状态行提示已暂停", "已暂停" in page.status.text(), page.status.text())
    check("暂停：不再收到新帧", page._last_index == idx0,
          f"暂停后帧号保持 {idx0}")
    frozen_ok = (frozen is None and page.skeleton._pose is None) or (
        frozen is not None and page.skeleton._pose is not None
        and np.array_equal(frozen, page.skeleton._pose))
    check("暂停：骨架保持当前帧姿态", frozen_ok)
    window.grab().save(os.path.join(SHOT_DIR, "dualview_paused.png"))
    print("  截图：docs/figures/dualview_paused.png")

    page.pause_button.click()
    resumed = wait_for(app, lambda: page._last_index > idx0, timeout=6.0)
    check("继续：恢复推进帧", resumed and page.pause_button.text() == "暂停",
          f"继续后帧号 {page._last_index}")

    page.stop_button.click()
    finished = wait_for(app, lambda: page.worker is not None and page.worker.isFinished(),
                        timeout=10.0)
    pump(app, 0.15)
    check("结束/停止：线程结束并恢复按钮",
          finished and page.start_button.isEnabled() and not page.stop_button.isEnabled()
          and not page.pause_button.isEnabled(),
          page.status.text())
    check("停止后保留最后一帧画面与骨架",
          page.view.has_image and page.skeleton.has_pose)
    check("停止后仍触发训练记录写入入口（测试中为桩）",
          bool(saved_calls) and int(saved_calls[-1][0]) >= 1,
          f"counted={saved_calls[-1][0] if saved_calls else '—'}")

    # ---------------- T3 无人体空态
    blank = os.path.join(ROOT, "data", "processed", "gui", "_test_nobody.mp4")
    os.makedirs(os.path.dirname(blank), exist_ok=True)
    make_blank_video(blank)
    page.load_video(blank)
    check("切换视频：清空旧画面与旧骨架",
          (not page.view.has_image) and (not page.skeleton.has_pose),
          f"skeleton.empty_text={page.skeleton.empty_text!r}")
    page._start()
    blanks: list[object] = []
    page.worker.frame_ready.connect(lambda img, st: blanks.append(st))
    ok = wait_for(app, lambda: page._last_index >= 4 or (page._last_index < 0
                                                          and page.worker.isFinished()),
                  timeout=10.0)
    if not ok:
        ok = wait_for(app, lambda: page._last_index >= 4, timeout=6.0)
    pump(app, 0.1)
    check("无人体：左侧仍有原始画面", page.view.has_image)
    check("无人体：右侧空状态、不保留假骨架",
          not page.skeleton.has_pose and page.skeleton.empty_text == "未检测到人体",
          f"skeleton.empty_text={page.skeleton.empty_text!r}")
    check("无人体：landmarks 为 None",
          bool(blanks) and all(st.landmarks is None for st in blanks),
          f"样本 {len(blanks)} 帧")
    window.grab().save(os.path.join(SHOT_DIR, "dualview_no_body.png"))
    print("  截图：docs/figures/dualview_no_body.png")
    wait_for(app, lambda: page.worker is not None and page.worker.isFinished(), timeout=8.0)
    pump(app, 0.15)

    # ---------------- T4 切换来源清理
    page.source_combo.setCurrentIndex(page.source_combo.findData("camera"))
    pump(app, 0.1)
    check("切换来源（→摄像头）：旧骨架清空",
          (not page.skeleton.has_pose) and (not page.view.has_image),
          f"skeleton.empty_text={page.skeleton.empty_text!r}")
    page.source_combo.setCurrentIndex(page.source_combo.findData("video"))
    page.load_video(video)
    pump(app, 0.1)

    # ---------------- T5 关键点可见度过滤
    pose_cfg = config_module.load_pose_config()["pose"]
    act_cfg = config_module.load_json(os.path.join(ROOT, "configs", "squat.json"))
    sample = None
    for _, st in collected:
        if st.landmarks is not None:
            sample = np.asarray(st.landmarks, dtype=np.float64).copy()
            break
    if sample is not None:
        base_edges = SkeletonCanvas.visible_edges(sample)
        vertices = sorted({a for a, _, _ in base_edges} | {b for _, b, _ in base_edges})
        target = next((v for v in vertices if sample[v, 3] >= 0.5 and
                       sum(1 for a, b, _ in base_edges if v in (a, b)) >= 2), None)
        if target is None:
            target = vertices[0] if vertices else -1
        if target >= 0:
            low = sample.copy()
            low[target, 3] = 0.2      # 选一个可见且带至少两条骨线的点，压低可见度
            edges_low = SkeletonCanvas.visible_edges(low)
            bad_edge = any(target in (a, b) for a, b, _ in edges_low)
            check(f"低可见度点不连：点 {target} 降到 0.2 后相关骨线消失",
                  (not bad_edge) and len(edges_low) < len(base_edges),
                  f"{len(base_edges)} → {len(edges_low)} 条骨线")
        else:
            check("低可见度点不连：样本无可用可见点", False)
        miss = sample.copy()
        miss[target, :2] = np.nan       # 关键点坐标缺失
        edges_miss = SkeletonCanvas.visible_edges(miss)
        check(f"关键点缺失（点 {target} 坐标为 NaN）：相关骨线不画",
              all(target not in (a, b) for a, b, _ in edges_miss)
              and len(edges_miss) < len(base_edges),
              f"{len(base_edges)} → {len(edges_miss)} 条骨线")
        none_vis = sample.copy()
        none_vis[:, 3] = 0.1
        page.skeleton.set_pose(none_vis, 720, 1280)
        check("全部低可见度：进入空态",
              (not page.skeleton.has_pose)
              and page.skeleton.empty_text == "未检测到人体")
    else:
        check("可见度过滤测试（需要成功检测到人体的帧）", False)

    # ---------------- T5b 映射：不越界、居中、等比
    canvas = SkeletonCanvas()
    canvas.resize(640, 460)
    inside = total = 0
    worst_center = 0.0
    for _, st in collected:
        if st.landmarks is None or not st.width or not st.height:
            continue
        canvas.set_pose(st.landmarks, st.width, st.height)
        if not canvas.has_pose:
            continue
        pose = canvas._pose
        fw, fh = canvas._frame_size
        pts = pose[:, :2] * np.array([fw, fh], dtype=np.float64)
        vis = pose[:, 3]
        valid = (np.isfinite(vis) & (vis >= canvas.VIS_MIN)
                 & np.isfinite(pts).all(axis=1))
        if not bool(valid.any()):
            continue
        scale, ox, oy = canvas._transform(pts, valid)
        xs = pts[valid, 0] * scale + ox
        ys = pts[valid, 1] * scale + oy
        pad = max(26.0, min(640, 460) * 0.07)
        total += 1
        if (xs.min() >= pad - 0.05 and xs.max() <= 640 - pad + 0.05
                and ys.min() >= pad - 0.05 and ys.max() <= 460 - pad + 0.05):
            inside += 1
        cdx = abs((xs.min() + xs.max()) / 2 - 320) / 640
        cdy = abs((ys.min() + ys.max()) / 2 - 230) / 460
        worst_center = max(worst_center, cdx, cdy)
    check("骨架映射：各帧全部落在画布内边距内（不越界）",
          total > 0 and inside == total, f"{inside}/{total} 帧")
    check("骨架映射：人体包围盒居中", worst_center < 0.15,
          f"最大中心偏差 {worst_center * 100:.1f}%")

    page.skeleton.set_pose(None, 720, 1280)
    check("landmarks=None：空态文案为未检测到人体",
          (not page.skeleton.has_pose)
          and page.skeleton.empty_text == "未检测到人体")
    page.skeleton.set_empty("等待画面")

    # ---------------- T6 摄像头模式
    if not args.skip_camera:
        page.source_combo.setCurrentIndex(page.source_combo.findData("camera"))
        page.device_spin.setValue(0)
        pump(app, 0.1)
        page.record_check.setChecked(False)
        page._start()
        cam_states: list[object] = []
        if page.worker is not None:
            page.worker.frame_ready.connect(lambda img, st: cam_states.append(st))
        got = wait_for(app, lambda: page._last_index >= 8, timeout=8.0)
        pump(app, 0.2)
        if not got:
            finish_ok = page.worker is None or page.worker.isFinished() or True
            check("摄像头模式：拿到实时帧", False,
                  f"status={page.status.text()!r}")
        else:
            detected = sum(1 for st in cam_states if st.landmarks is not None)
            check("摄像头模式：拿到实时帧", True,
                  f"帧号={page._last_index}、采样 {len(cam_states)} 帧、检出 {detected} 帧")
            check("摄像头模式：左侧显示原始画面", page.view.has_image,
                  f"{page._last_image.width()}x{page._last_image.height()}")
            check("摄像头模式：右侧仅在有姿态时绘制（否则空态）",
                  page.skeleton.has_pose == bool(detected),
                  f"has_pose={page.skeleton.has_pose}")
        if page.worker is not None and page.worker.isRunning():
            page.stop_button.click()
            wait_for(app, lambda: page.worker.isFinished(), timeout=8.0)
        pump(app, 0.2)

    # ---------------- T7 帧同步独立验证
    if not args.skip_sync:
        result = check_frame_sync(app, video, pose_cfg, act_cfg, n=30)
        check("帧同步：左图 QImage 与源帧像素逐帧一致", result["pixel_bad"] == 0,
              f"{result['frames']} 帧中不一致 {result['pixel_bad']} 帧")
        check("帧同步：右侧 landmarks 与同帧独立推理一致",
              result["lm_mismatch"] == 0 and result["lm_max_diff"] < 1e-3,
              f"最大差 {result['lm_max_diff']:.2e}")
        check("帧同步：每帧都带原始分辨率", result["detached"] == 0)

    print("\n" + ("全部通过" if not failures else "未通过：" + "、".join(failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
