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


class FrameResult:
    """单帧处理结果。"""

    __slots__ = ("frame", "landmarks", "infer_ms")

    def __init__(self, frame: np.ndarray, landmarks: np.ndarray | None, infer_ms: float) -> None:
        self.frame = frame
        self.landmarks = landmarks
        self.infer_ms = infer_ms

    @property
    def detected(self) -> bool:
        return self.landmarks is not None


class PosePipeline:
    """姿态处理管线。无状态，可重复用于多个视频源。"""

    def __init__(self, estimator: PoseEstimator, draw_config: dict | None = None) -> None:
        self.estimator = estimator
        cfg = draw_config or {}
        self.visibility_threshold = float(cfg.get("visibility_threshold", 0.5))
        self.line_thickness = int(cfg.get("line_thickness", 3))
        self.circle_radius = int(cfg.get("circle_radius", 4))
        self.hud = bool(cfg.get("hud", True))

    # ---------- 单帧 ----------

    def step(self, frame_bgr: np.ndarray) -> FrameResult:
        """处理单帧，返回带叠加标注的帧与关键点。"""
        t0 = time.perf_counter()
        landmarks = self.estimator.process(frame_bgr)
        infer_ms = (time.perf_counter() - t0) * 1000.0

        canvas = frame_bgr.copy()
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
        lines = [
            f"frame {frame_index}" + (f"/{total}" if total > 0 else ""),
            f"infer {infer_ms:.1f} ms",
            f"pose {'OK' if detected else 'LOST'}",
        ]
        return skeleton.draw_hud(frame, lines)

    # ---------- 批量 ----------

    @staticmethod
    def _resize_keep_ratio(frame: np.ndarray, max_side: int | None) -> np.ndarray:
        if not max_side:
            return frame
        height, width = frame.shape[:2]
        longest = max(height, width)
        if longest <= max_side:
            return frame
        scale = max_side / float(longest)
        return cv2.resize(
            frame,
            (int(round(width * scale)), int(round(height * scale))),
            interpolation=cv2.INTER_AREA,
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

                if writer_cap is None:
                    height, width = annotated.shape[:2]
                    os.makedirs(os.path.dirname(os.path.abspath(out_video)), exist_ok=True)
                    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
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
