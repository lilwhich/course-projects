"""摄像头采集 + MediaPipe 手势识别。

两根线程各司其职：
  capture 线程  只负责读帧、镜像、更新最新画面（保证推流不被识别拖慢）
  detect  线程  取最新画面做关键点识别，判定手势、编码 JPEG、画出观测画面

对外暴露的只有三样东西：最新 JPEG、当前判定手势、稳定手势。
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import Counter, deque

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("GLOG_minloglevel", "3")

import cv2
import mediapipe as mp

ROCK = "rock"
SCISSORS = "scissors"
PAPER = "paper"
NONE = "none"

LABEL_EN = {ROCK: "ROCK", SCISSORS: "SCISSORS", PAPER: "PAPER", NONE: "NONE"}
LABEL_CN = {ROCK: "石头", SCISSORS: "剪刀", PAPER: "布", NONE: "无手势"}

# 对比度色板（BGR），供观测画面使用
_COLOR = {
    ROCK: (90, 180, 255),
    SCISSORS: (255, 200, 90),
    PAPER: (120, 240, 160),
    NONE: (170, 170, 170),
}

# 指尖 / 近端指节在 MediaPipe 21 点中的下标
_TIPS = {4: 2, 8: 6, 12: 10, 16: 14, 20: 18}  # 拇指用 MCP(2) 作参照

# 判定某指伸直的阈值：指尖到手腕的距离须超过近端指节到手腕距离的这么多倍。
# 调小更灵敏（易把弯曲认成伸直），调大更严格。1.08 是实测折中值。
FINGER_RATIO = 1.08

# 手离镜头太远时像素差被压缩，另加一道按掌宽的绝对量兜底。
MIN_TIP_REACH = 0.12

mp_hands = mp.solutions.hands


def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def classify(lms, scale: float) -> str:
    """由 21 个归一化关键点判定石头/剪刀/布。

    判据：指尖到手腕的距离 > 对应近端指节到手腕的距离 * 1.08，即视为该指伸出。
    该判据与手的朝向、旋转无关，比比较 y 坐标稳。
    """
    wrist = lms[0]
    flags = {}
    for tip_idx, ref_idx in _TIPS.items():
        tip_d = _dist(lms[tip_idx], wrist)
        ref_d = _dist(lms[ref_idx], wrist)
        # 手离镜头很远时像素差被压缩，用 scale 做一个绝对量兜底
        flags[tip_idx] = tip_d > ref_d * FINGER_RATIO and tip_d > scale * MIN_TIP_REACH

    thumb = flags[4]
    index = flags[8]
    middle = flags[12]
    ring = flags[16]
    pinky = flags[20]
    four = [index, middle, ring, pinky]

    if all(four):
        return PAPER
    if index and middle and not ring and not pinky:
        return SCISSORS
    if not any(four):
        return ROCK                      # 拇指单独翘起也算石头
    return NONE


class GestureCamera:
    """摄像头 + 识别。线程安全地对外提供最新画面与手势。"""

    def __init__(self, index: int = 0, width: int = 640, height: int = 480,
                 stable_frames: int = 5, mirror: bool = True):
        self.index = index
        self.width = width
        self.height = height
        self.mirror = mirror
        self.stable_frames = stable_frames

        self._lock = threading.Lock()
        self._raw = None          # 最新原始帧（BGR）
        self._jpeg = None         # 最新观测帧（画了骨架与判定）
        self._current = NONE      # 当前帧判定
        self._stable = NONE       # 连续多帧一致的稳定判定
        self._history: deque[str] = deque(maxlen=stable_frames)
        self._fps = 0.0
        self._still = 0

        self._running = False
        self._cap: cv2.VideoCapture | None = None
        self._harness = None
        self._threads: list[threading.Thread] = []
        self.error: str | None = None

    # ---------- 生命周期 ----------

    def start(self) -> bool:
        self._cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not self._cap.isOpened():
            self._cap.release()
            self._cap = cv2.VideoCapture(self.index)
        if not self._cap.isOpened():
            self.error = ("摄像头打不开：可能被别的程序占用，"
                          "或系统「隐私和安全性 → 相机」里没允许桌面应用访问")
            return False

        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self._harness = mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            model_complexity=0,          # 轻量模型，CPU 上更跟手
            min_detection_confidence=0.6,
            min_tracking_confidence=0.5,
        )

        self._running = True
        for fn in (self._capture_loop, self._detect_loop):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self._threads.append(t)

        # 等第一帧，避免网页打开时空白
        deadline = time.time() + 3.0
        while time.time() < deadline and self.get_jpeg() is None:
            time.sleep(0.03)
        return True

    def stop(self) -> None:
        self._running = False
        for t in self._threads:
            t.join(timeout=1.0)
        if self._cap:
            self._cap.release()
        if self._harness:
            self._harness.close()

    # ---------- 线程 ----------

    def _capture_loop(self) -> None:
        prev = None
        while self._running:
            ok, frame = self._cap.read()
            if not ok:
                time.sleep(0.02)
                continue
            if self.mirror:
                frame = cv2.flip(frame, 1)

            # 真摄像头即使对着白墙也有噪点，画面逐字节不动基本只有一种可能：
            # 系统相机权限被关，驱动返回的是那张固定的占位图。
            if prev is not None:
                if cv2.absdiff(frame, prev).mean() < 0.01:
                    self._still += 1
                else:
                    self._still = 0
            prev = frame

            with self._lock:
                self._raw = frame

    def _detect_loop(self) -> None:
        last = time.time()
        while self._running:
            with self._lock:
                frame = None if self._raw is None else self._raw.copy()
            if frame is None:
                time.sleep(0.01)
                continue

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = self._harness.process(rgb)

            gesture = NONE
            if result.multi_hand_landmarks:
                lms = result.multi_hand_landmarks[0].landmark
                span = max(_dist(lms[0], lms[12]), 1e-6)
                gesture = classify(lms, span)
                self._draw(frame, lms, gesture)

            self._push_history(gesture)

            now = time.time()
            dt = now - last
            last = now
            if dt > 0:
                self._fps = self._fps * 0.85 + (1.0 / dt) * 0.15

            self._draw_hud(frame, gesture)
            ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
            if ok:
                with self._lock:
                    self._jpeg = buf.tobytes()
                    self._current = gesture

    def _push_history(self, gesture: str) -> None:
        with self._lock:
            self._history.append(gesture)
            # 需要连续 stable_frames 帧同一个手势才提升为"稳定"
            if len(self._history) == self.stable_frames:
                top, cnt = Counter(self._history).most_common(1)[0]
                if cnt >= self.stable_frames - 1 and top != NONE:
                    self._stable = top
                elif cnt == self.stable_frames and top == NONE:
                    self._stable = NONE
                # 抖动状态保持上一次稳定值，不清空

    # ---------- 绘制 ----------

    def _draw(self, frame, lms, gesture: str) -> None:
        h, w = frame.shape[:2]
        color = _COLOR[gesture]
        pts = [(int(p.x * w), int(p.y * h)) for p in lms]
        for a, b in mp_hands.HAND_CONNECTIONS:
            cv2.line(frame, pts[a], pts[b], color, 2, cv2.LINE_AA)
        for i, p in enumerate(pts):
            r = 5 if i in _TIPS else 3
            cv2.circle(frame, p, r, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, p, r, color, 1, cv2.LINE_AA)

    def _draw_hud(self, frame, gesture: str) -> None:
        h, w = frame.shape[:2]
        color = _COLOR[gesture]
        cv2.rectangle(frame, (0, 0), (w, 46), (18, 18, 22), -1)
        cv2.putText(frame, LABEL_EN[gesture], (14, 34),
                    cv2.FONT_HERSHEY_DUPLEX, 0.95, color, 2, cv2.LINE_AA)
        cv2.putText(frame, f"{self._fps:4.1f} fps", (w - 120, 32),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (150, 150, 150), 1, cv2.LINE_AA)

    # ---------- 对外读取 ----------

    def get_jpeg(self) -> bytes | None:
        with self._lock:
            return self._jpeg

    @property
    def current(self) -> str:
        with self._lock:
            return self._current

    @property
    def stable(self) -> str:
        with self._lock:
            return self._stable

    def freeze(self) -> str:
        """定格：返回此刻的稳定手势，并把历史压满，防止随后几帧左右判定。"""
        with self._lock:
            g = self._stable
            self._history.clear()
            for _ in range(self.stable_frames):
                self._history.append(g)
            return g

    def reset(self) -> None:
        with self._lock:
            self._history.clear()
            self._stable = NONE
            self._current = NONE

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def frozen(self) -> bool:
        """画面连续约 1.5 秒完全不变。"""
        return self._still > 45
