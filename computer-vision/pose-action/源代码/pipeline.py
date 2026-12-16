# ══════════════════════════════════════════════════════════════════════════
#  管线 —— pipeline.py
#
#  一句话：把「读一帧 → 估姿态 → 画骨架」包成一个 step()，谁来调都一样。
#
#  这个文件在两处被用到，而且必须是**同一个** step()：
#      离线分析（analysis.landmarks_from_video）
#      实时窗口（src/realtime.py）
#      成片渲染（tools/render_analysis_video.py）
#
#  为什么强调「同一个」？
#      演示时看到的画面，和评估时算出的数字，如果来自两段不同的代码，
#      迟早会出现「视频里数了 8 次，报告里写 6 次」这种对不上的事故。
#      共用 step() 从结构上排除了这种可能。
#
#  读的顺序：
#      ① FrameResult   单帧结果的形状
#      ② step()        核心，只有十行
#      ③ run_to_video() 批量写视频与 CSV（离线实验用）
# ══════════════════════════════════════════════════════════════════════════

"""处理管线：视频源 → 姿态估计 → 骨架叠加。

上层只需构造 Pipeline 并逐帧调用 step()，即可在 GUI 里实时刷新；
离线批处理用 run_to_video()。两条通道共用同一套 step()，
保证线上与线下行为一致，不出现「演示正常、评估乱套」的分叉。
"""

from __future__ import annotations

import os
import time

import cv2
import numpy as np

import landmarks_io
import skeleton
from pose_estimator import PoseEstimator
from video_source import VideoSource


# ══════════════════════════════════════════════════════════════════════════
#  ① 单帧结果的形状
# ══════════════════════════════════════════════════════════════════════════


class FrameResult:
    """单帧处理结果。

    __slots__ 是为了省内存：一帧要造一个对象，长视频会造上万个，
    没有 __slots__ 的对象每个都带一个 __dict__，白占几十字节。

    frame      画好骨架的画面（BGR）
    landmarks  (33,4) 关键点，未检出为 None
    infer_ms   这一帧的推理耗时（毫秒），用于性能统计
    """

    __slots__ = ("frame", "landmarks", "infer_ms")

    def __init__(self, frame: np.ndarray, landmarks: np.ndarray | None, infer_ms: float) -> None:
        self.frame = frame
        self.landmarks = landmarks
        self.infer_ms = infer_ms

    @property
    def detected(self) -> bool:
        """这一帧有没有检出人体。等价于 landmarks is not None。"""
        return self.landmarks is not None


# ══════════════════════════════════════════════════════════════════════════
#  ② 核心：单帧处理
# ══════════════════════════════════════════════════════════════════════════


class PosePipeline:
    """姿态处理管线。无状态，可重复用于多个视频源。

    「无状态」很重要：它自己不记帧号、不记上一个动作做到哪。
    所有跟时间有关的状态（计数、状态机）都在别的模块里。
    这样同一个 pipeline 可以先跑一段视频、再跑另一段，互不影响。
    """

    def __init__(self, estimator: PoseEstimator, draw_config: dict | None = None) -> None:
        self.estimator = estimator
        cfg = draw_config or {}
        self.visibility_threshold = float(cfg.get("visibility_threshold", 0.5))
        self.line_thickness = int(cfg.get("line_thickness", 3))
        self.circle_radius = int(cfg.get("circle_radius", 4))
        self.hud = bool(cfg.get("hud", True))

    # ---------- 单帧 ----------

    def step(self, frame_bgr: np.ndarray) -> FrameResult:
        """处理单帧，返回带叠加标注的帧与关键点。

        三步，顺序不能换：
            ① 计时开始 → 推理 → 计时结束（只统计推理，不含画图）
            ② 复制一份画面再画骨架（不污染调用方传进来的原帧）
            ③ 返回结果

        为什么要复制画面？
            cv2 的绘制是原地改数组。直接画会把调用方手里的原帧改掉，
            之后想用原帧做别的事（比如另存证据帧）就晚了。
        代价是每帧一次内存拷贝，640×480 下约 0.9 MB，实测可忽略。
        """
        t0 = time.perf_counter()
        landmarks = self.estimator.process(frame_bgr)     # ① 推理
        infer_ms = (time.perf_counter() - t0) * 1000.0

        canvas = frame_bgr.copy()                         # ② 复制再画
        canvas = skeleton.draw_pose(
            canvas,
            landmarks,
            visibility_threshold=self.visibility_threshold,
            line_thickness=self.line_thickness,
            circle_radius=self.circle_radius,
        )
        return FrameResult(canvas, landmarks, infer_ms)

    def annotate_hud(
        self,
        frame: np.ndarray,
        frame_index: int,
        total: int,
        infer_ms: float,
        detected: bool,
    ) -> np.ndarray:
        """在画面左上角叠三行信息：帧号、推理耗时、姿态状态。

        ★ 这里只能写 ASCII。
          OpenCV 的 putText 用的是 Hershey 矢量字体，没有中文字形，
          写中文会变成一排方块。全项目的画面文字都遵守这条。
        """
        lines = [
            f"frame {frame_index}" + (f"/{total}" if total > 0 else ""),
            f"infer {infer_ms:.1f} ms",
            f"pose {'OK' if detected else 'LOST'}",
        ]
        return skeleton.draw_hud(frame, lines)

    # ---------- 批量 ----------

    @staticmethod
    def _resize_keep_ratio(frame: np.ndarray, max_side: int | None) -> np.ndarray:
        """按长边等比缩小，不裁切、不改宽高比。

        为什么必须等比？
            宽高比一改，像素坐标里算出的角度就全错了——
            横竖方向被拉伸的比例不同，角度会被系统性地压扁或拉长。
            所以这里只缩放、不拉伸。
        """
        if not max_side:
            return frame
        height, width = frame.shape[:2]
        longest = max(height, width)
        if longest <= max_side:
            return frame                            # 本来就够小，不动
        scale = max_side / float(longest)
        return cv2.resize(
            frame,
            (int(round(width * scale)), int(round(height * scale))),
            interpolation=cv2.INTER_AREA,           # 缩小用 INTER_AREA，细节保留最好
        )

    def run_to_video(
        self,
        source: VideoSource,
        out_video: str,
        out_csv: str | None = None,
        max_frames: int | None = None,
        output_max_side: int | None = None,
        progress_every: int = 30,
        verbose: bool = True,
    ) -> dict:
        """跑完一个视频源，写出叠加视频与关键点 CSV，返回统计字典。

        注意：输出视频的帧率取源帧率，逐帧一一对应，不做抽帧也不做补帧，
        保证视频、CSV 与源帧号三方对齐。

        ★ 「三方对齐」是这一段的全部意义：
            输出视频第 100 帧  =  源视频第 100 帧  =  CSV 里 frame=100 那一行
          任何一处错位，后面「拿帧号去查角度」的调试手段就全废了。

        返回的字典里除了路径，还有检出率与推理耗时的分位数（p50 / p95 / max），
        这些数直接进报告的「性能」一节。
        """
        if not source.is_open:
            source.open()

        writer_cap: cv2.VideoWriter | None = None
        csv_fh = None
        csv_writer = None
        if out_csv:
            csv_fh, csv_writer = landmarks_io.open_writer(out_csv)

        source_fps = source.fps
        total = source.frame_count
        infer_times: list[float] = []
        frames_read = 0
        frames_detected = 0
        start = time.perf_counter()

        try:
            while True:
                ok, frame = source.read()
                if not ok or frame is None:
                    break

                result = self.step(frame)
                frame_idx = frames_read  # 0 起，与源帧号、CSV 三方对齐
                frames_read += 1
                frames_detected += int(result.detected)
                infer_times.append(result.infer_ms)

                annotated = self._resize_keep_ratio(result.frame, output_max_side)
                if self.hud:
                    annotated = self.annotate_hud(
                        annotated, frame_idx, total, result.infer_ms, result.detected
                    )

                # 视频写入器按第一帧的尺寸创建，之后每帧尺寸必须一致
                if writer_cap is None:
                    height, width = annotated.shape[:2]
                    os.makedirs(os.path.dirname(os.path.abspath(out_video)), exist_ok=True)
                    fourcc = cv2.VideoWriter_fourcc(*"mp4v")   # mp4v：不依赖外部编码器
                    writer_cap = cv2.VideoWriter(out_video, fourcc, source_fps, (width, height))
                    if not writer_cap.isOpened():
                        raise RuntimeError(f"无法创建输出视频：{out_video}")
                writer_cap.write(annotated)

                if csv_writer is not None:
                    landmarks_io.write_row(
                        csv_writer, frame_idx, frame_idx / source_fps, result.landmarks
                    )

                if verbose and progress_every and frames_read % progress_every == 0:
                    elapsed = time.perf_counter() - start
                    print(
                        f"  [{frames_read:5d}/{total if total else '?'}] "
                        f"{frames_read / elapsed:5.1f} fps  "
                        f"infer {result.infer_ms:5.1f} ms  "
                        f"detect {frames_detected / frames_read * 100:5.1f}%",
                        flush=True,
                    )

                if max_frames and frames_read >= max_frames:
                    break
        finally:
            # 写入器不释放，输出的 mp4 会没有索引、打不开
            if writer_cap is not None:
                writer_cap.release()
            if csv_fh is not None:
                csv_fh.close()

        elapsed = time.perf_counter() - start
        arr = np.asarray(infer_times, dtype=np.float64) if infer_times else np.zeros(1)
        return {
            "source": source.name,
            "frames": frames_read,
            "detected": frames_detected,
            "detect_rate": frames_detected / frames_read if frames_read else 0.0,
            "elapsed_s": elapsed,
            "throughput_fps": frames_read / elapsed if elapsed > 0 else 0.0,
            "infer_mean_ms": float(arr.mean()),
            "infer_p50_ms": float(np.percentile(arr, 50)),
            "infer_p95_ms": float(np.percentile(arr, 95)),
            "infer_max_ms": float(arr.max()),
            "out_video": out_video,
            "out_csv": out_csv,
        }


# ══════════════════════════════════════════════════════════════════════════
#  这个文件的「为什么」速答
#
#  Q：为什么要单独搞一个「管线」层，不在 analysis.py 里直接读帧推理？
#  A：因为三条路（离线、实时、成片渲染）都要「读帧 + 推理 + 画骨架」，
#     这三件事必须一模一样。抽出来放这儿，三处共用。
#     analysis.py 只管「算」，pipeline.py 只管「取和画」，职责不混。
#
#  Q：为什么输出视频固定 mp4v 编码？
#  A：mp4v 是 OpenCV 自带的编码器，不需要额外装 FFmpeg 的 H.264 库。
#     代价是文件偏大（12 秒约 16 MB）。课程项目优先「拿来就能跑」，
#     换成 H.264 要用户自己配编码器，容易在答辩机器上翻车。
#
#  Q：为什么统计的是 p95 而不是平均值？
#  A：平均值会被个别慢帧盖住。用户感受到的「卡」，取决于最慢的那几帧，
#     p95 更接近体感。实测 full 档 p95 约 26.5 ms，均值 23~25 ms。
# ══════════════════════════════════════════════════════════════════════════
