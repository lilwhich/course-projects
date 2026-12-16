"""实时分析：逐帧喂入画面，在线计数与逐次评分。

与离线链路（src/analysis.py）的区别只在输入方式：
    离线 = 先提完整个视频的关键点，再统一平滑、计数、分段、评分；
    实时 = 每帧提关键点，用因果平滑（只看已到达的帧），计数与评分
           仍调用 counter / quality 的同一套实现，不另写判据。

两处必然的差异：
  · 因果平滑存在约 2 帧相位滞后（用滑窗中值，不能用居中窗口）；
  · 自适应阈值需要预热，前若干帧用配置里的固定阈值。

本模块不含动作专属逻辑，动作差异全部来自 configs/<动作>.json。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np

import adaptive as adaptive_module
import analysis as analysis_module
import counter as counter_module
import features as features_module
import quality as quality_module
from pose_estimator import PoseEstimator

NAN = float("nan")


@dataclass
class LiveFrame:
    """一帧的实时状态。"""

    index: int = 0
    time_s: float = 0.0
    landmarks: np.ndarray | None = None
    angle: float = NAN
    state: int = counter_module.STATE_UNKNOWN
    count: int = 0
    segments: int = 0
    last_score: float = NAN
    last_grade: str = ""
    mean_score: float = NAN
    thresholds: tuple[float, float] = (NAN, NAN)
    side: str = ""
    message: str = ""
    confidence: float = NAN          # 当前帧 33 点平均可见度（0~1），供界面显示
    width: int = 0                   # 当前帧原始分辨率，归一化坐标映射回画布用
    height: int = 0
    reps: list = field(default_factory=list)   # 已完成的次：(序号, 分数, 等级)


class RealtimeAnalyzer:
    """逐帧分析器。

    用法：
        analyzer = RealtimeAnalyzer(action_config, pose_config)
        while 有帧:
            state = analyzer.step(frame_bgr, time_s)
        analyzer.close()
    """

    def __init__(self, action_config: dict, pose_config: dict,
                 adaptive: bool = False, side: str | None = None) -> None:
        self.action_config = dict(action_config)
        self.primary_angle = str(action_config.get("primary_angle", "knee"))
        self.vis_min = float(action_config.get("visibility_threshold", 0.5))

        smoothing_config = dict(action_config.get("smoothing", {}))
        self.median_window = max(1, int(smoothing_config.get("median_window", 5)))
        self.sigma_window = max(1, int(smoothing_config.get("sigma_window", 7)))
        self.n_sigma = float(smoothing_config.get("n_sigma", 2.0))
        self.ema_alpha = smoothing_config.get("ema_alpha")

        self.counter_config = dict(action_config.get("counter", {}))
        self.adaptive = bool(adaptive)
        self.adaptive_config = dict(self.counter_config.get("adaptive", {}))
        self.counter = counter_module.HysteresisCounter.from_config(self.counter_config)

        self.quality_config = dict(action_config.get("quality", {}))
        self.aux_names = self._aux_names()

        self.estimator = PoseEstimator.from_config(pose_config)

        # 序列：与离线 analyse() 的中间量一一对应
        self._times: list[float] = []
        self._fused_raw: list[float] = []
        self._angles: list[float] = []
        self._left_raw: list[float] = []
        self._right_raw: list[float] = []
        self._aux_raw: dict[str, list[float]] = {name: [] for name in self.aux_names}
        self._states: np.ndarray = np.zeros(0, dtype=np.int8)

        # 关键点原样留存，供停止时走离线链路复算（与离线结果逐位一致）
        self._stack: list[np.ndarray] = []
        self._width = 0
        self._height = 0
        self._blank = np.full((PoseEstimator.NUM_LANDMARKS, 4), np.nan, dtype=np.float32)
        self._final_report = None
        self._last_mean = NAN

        self._side = side
        self._valid = {"left": 0, "right": 0}
        self._ema_state = NAN
        self._thresholds = (
            float(self.counter_config.get("down_threshold", 110.0)),
            float(self.counter_config.get("up_threshold", 150.0)),
        )
        self._report = None
        self._count = 0
        self._index = 0
        self._ratio = NAN

    # ---------------------------------------------------------------- 准备

    def _aux_names(self) -> list[str]:
        metrics = (self.quality_config.get("metrics")
                   or quality_module.DEFAULT_QUALITY_CONFIG["metrics"])
        names = {
            str(spec["series"]) for spec in metrics.values()
            if str(spec.get("kind", "")) == "deviation" and spec.get("series")
        }
        return sorted(names)

    # ---------------------------------------------------------------- 单帧

    def step(self, frame_bgr: np.ndarray, time_s: float) -> LiveFrame:
        """处理一帧，返回当前状态。frame_bgr 为 OpenCV 的 BGR 图像。"""
        height, width = frame_bgr.shape[:2]
        self._width, self._height = int(width), int(height)
        landmarks = self.estimator.process(frame_bgr)
        self._times.append(float(time_s))
        self._index += 1

        if landmarks is None:
            self._stack.append(self._blank.copy())
            self._push_blank()
            return self._emit(None, message="未检测到人体")

        self._stack.append(np.asarray(landmarks, dtype=np.float32).copy())

        single = np.asarray(landmarks, dtype=np.float32)[None, ...]
        table = features_module.extract_features(single, width, height, self.vis_min)
        left = float(table[f"left_{self.primary_angle}_deg"][0])
        right = float(table[f"right_{self.primary_angle}_deg"][0])

        self._valid["left"] += int(np.isfinite(left))
        self._valid["right"] += int(np.isfinite(right))
        if self._side is None and (self._valid["left"] + self._valid["right"]) >= 15:
            self._side = "left" if self._valid["left"] >= self._valid["right"] else "right"

        fused = self._fuse(left, right)
        self._left_raw.append(left)
        self._right_raw.append(right)
        self._fused_raw.append(fused)
        for name in self.aux_names:
            self._aux_raw[name].append(self._aux_value(table, name, single, width, height))

        self._ratio = float(
            features_module.body_plane_ratio(
                np.asarray(landmarks, dtype=np.float32)[None, ...], width, height, self.vis_min
            )
        )

        angle = self._smooth()
        self._angles.append(angle)
        self._update_counter()
        return self._emit(landmarks)

    def _fuse(self, left: float, right: float) -> float:
        """按主测侧取角，主测侧无效时用另一侧补——与 features.fuse_sides 同义。"""
        if self._side == "right":
            primary, secondary = right, left
        else:
            primary, secondary = left, right
        if np.isfinite(primary):
            return primary
        return secondary if np.isfinite(secondary) else NAN

    def _aux_value(self, table: dict, name: str, landmarks: np.ndarray,
                   width: int, height: int) -> float:
        """辅助序列取值：trunk_tilt 为单一序列，其余取主测侧、双侧互补。"""
        if name == "trunk_tilt":
            return float(table["trunk_tilt_deg"][0])
        other = "right" if self._side == "left" else "left"
        primary = float(table[f"{self._side or 'left'}_{name}_deg"][0])
        secondary = float(table[f"{other}_{name}_deg"][0])
        if np.isfinite(primary):
            return primary
        return secondary if np.isfinite(secondary) else NAN

    def _smooth(self) -> float:
        """因果平滑：滑窗中值 → 滑窗 sigma 截尾均值 →（可选）EMA。"""
        tail = np.asarray(self._fused_raw[-self.median_window:], dtype=np.float64)
        finite = tail[np.isfinite(tail)]
        if finite.size == 0:
            return NAN
        value = float(np.median(finite))

        wider = np.asarray(self._fused_raw[-self.sigma_window:], dtype=np.float64)
        pool = wider[np.isfinite(wider)]
        if pool.size >= 3:
            mean = float(pool.mean())
            std = float(pool.std())
            kept = pool[np.abs(pool - mean) <= self.n_sigma * std] if std > 0 else pool
            if kept.size:
                value = 0.5 * value + 0.5 * float(kept.mean())

        if self.ema_alpha:
            alpha = float(self.ema_alpha)
            base = self._ema_state if np.isfinite(self._ema_state) else value
            value = alpha * value + (1.0 - alpha) * base
        self._ema_state = value
        return value

    def _push_blank(self) -> None:
        """姿态丢失帧：序列补 NaN，状态保持不变。"""
        self._fused_raw.append(NAN)
        self._angles.append(NAN)
        self._left_raw.append(NAN)
        self._right_raw.append(NAN)
        for name in self.aux_names:
            self._aux_raw[name].append(NAN)
        last = int(self._states[-1]) if self._states.size else counter_module.STATE_UNKNOWN
        self._states = np.append(self._states, np.int8(last))

    def _update_counter(self) -> None:
        angles = np.asarray(self._angles, dtype=np.float64)
        times = np.asarray(self._times, dtype=np.float64)

        if self.adaptive and angles.size >= 30 and self._index % 10 == 0:
            suggestion = adaptive_module.suggest_from_config(angles, self.adaptive_config)
            if suggestion is not None:
                down = float(suggestion.down_threshold)
                up = float(suggestion.up_threshold)
                # 阈值抖动会让状态机反复翻转，故只在变化超过 5° 时更新
                if (abs(down - self._thresholds[0]) > 5.0
                        or abs(up - self._thresholds[1]) > 5.0):
                    self.counter.down_threshold = down
                    self.counter.up_threshold = up
                    self._thresholds = (down, up)

        result = self.counter.run(angles, times)
        before = int(self._states[-1]) if self._states.size else -1
        self._states = result.states
        now = int(self._states[-1]) if self._states.size else -1
        count_changed = int(result.count) != self._count
        self._count = int(result.count)

        # 计次点在首次越阈，此刻回程尚未结束，按此算分必然偏低。
        # 故状态翻转时补算一次，另每 10 帧（约 1/3 秒）定期重算，
        # 让「最近一次」在动作回到站立后收敛到最终分。
        if count_changed or now != before or self._index % 10 == 0:
            self._rebuild_report()

    def _rebuild_report(self) -> None:
        """次数变化时重算逐次评分。

        用「到当前为止」的全部序列重跑 analyze_reps，与离线同一函数。
        次数增多后，「无信息量不计分」的判定会随之细化，早前几项的分数可能
        出现小幅变化——这是同一口径下的正常收敛，不是重新计数。
        """
        if not self._angles:
            return
        angles = np.asarray(self._angles, dtype=np.float64)
        times = np.asarray(self._times, dtype=np.float64)
        aux = {name: np.asarray(values, dtype=np.float64)
               for name, values in self._aux_raw.items()}
        try:
            self._report = quality_module.analyze_reps(
                angle=angles,
                states=self._states,
                times=times,
                sides=(np.asarray(self._left_raw, dtype=np.float64),
                       np.asarray(self._right_raw, dtype=np.float64)),
                aux=aux,
                view_ratio=self._ratio,
                config=self.quality_config,
            )
        except Exception:
            self._report = None

    # ---------------------------------------------------------------- 输出

    def _emit(self, landmarks, message: str = "") -> LiveFrame:
        angle = self._angles[-1] if self._angles else NAN
        state = int(self._states[-1]) if self._states.size else counter_module.STATE_UNKNOWN
        finished = self._final_report is not None
        active = self._final_report if finished else self._report

        confidence = NAN
        if landmarks is not None:
            vis = np.asarray(landmarks, dtype=np.float64)[:, 3]
            vis = vis[np.isfinite(vis)]
            if vis.size:
                confidence = float(np.clip(vis.mean(), 0.0, 1.0))

        frame = LiveFrame(
            index=self._index - 1,
            time_s=self._times[-1] if self._times else 0.0,
            landmarks=landmarks,
            angle=angle,
            state=state,
            count=self._count,
            segments=int(active.count) if active is not None else 0,
            thresholds=self._thresholds,
            side=self._side or "",
            message=message,
            confidence=confidence,
            width=int(self._width),
            height=int(self._height),
        )
        if active is not None:
            # 动作尚未回到站立时，末段评分必然偏低，故标「进行中」不给分；
            # 停表后以最终结果为准。
            if finished or state == counter_module.STATE_UP:
                frame.last_score, frame.last_grade = self._last_rep(active)
                scores = [rep.score for rep in active.valid_reps
                          if np.isfinite(rep.score)]
                self._last_mean = float(np.mean(scores)) if scores else NAN
            else:
                frame.last_score, frame.last_grade = NAN, "进行中"
            frame.mean_score = self._last_mean
            frame.reps = self._completed(active, state, finished)
        return frame

    def _completed(self, report, state: int, finished: bool) -> list:
        """已完成的次。动作进行中时，末段尚未回到站立，不列入。"""
        items = list(report.reps)
        rows = []
        for pos, rep in enumerate(items):
            ongoing = (not finished and state != counter_module.STATE_UP
                       and pos == len(items) - 1)
            if ongoing:
                continue
            score = float(rep.score) if np.isfinite(rep.score) else NAN
            rows.append((int(rep.index), score,
                         str(quality_module.GRADE_LABELS_ZH.get(rep.grade, rep.grade))))
        return rows

    def _last_rep(self, report) -> tuple[float, str]:
        if report is None or not report.reps:
            return NAN, ""
        rep = report.reps[-1]
        grade = quality_module.GRADE_LABELS_ZH.get(rep.grade, rep.grade)
        return float(rep.score), str(grade)

    def finish(self):
        """停表：用缓存的关键点走离线链路复算，结果与离线逐位一致。

        运行中的评分是在线估计（因果平滑 + 末段未完成），停止时改用与离线
        完全相同的 analyse()，保证入库与展示的数字可复现。
        """
        if not self._stack:
            return self._report
        try:
            result = analysis_module.analyse(
                np.stack(self._stack, axis=0),
                np.asarray(self._times, dtype=np.float64),
                self._width, self._height,
                self.action_config, None, self.adaptive,
            )
        except Exception:
            return self._report
        self._report = result["report"]
        self._final_report = result["report"]
        self._count = int(result["counted"].count)
        self._states = result["counted"].states
        self._last_mean = NAN
        return self._final_report

    @property
    def report(self):
        return self._report

    def rows(self) -> list[dict]:
        """逐次明细，字段与训练记录库一致。"""
        if self._report is None:
            return []
        return [rep.as_row() for rep in self._report.reps]

    def close(self) -> None:
        self.estimator.close()
