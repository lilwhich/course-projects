"""实时双视图的两个画布：左侧原始画面，右侧骨骼姿态。

两者只做「显示」，不做推理：
  · FrameView 保存 LiveWorker 发来的原始帧 QImage，按控件当前尺寸等比例铺开；
  · SkeletonCanvas 接收同一帧的 33 个关键点（归一化坐标 + 可见度），在纯深色
    背景上只画关键点与骨骼连线。

右侧骨架的全部数据来自 RealtimeAnalyzer.step() 返回的 landmarks——与左侧画面
来自同一次 step、同一个 frame，因此天然同帧，不存在第二套推理。

映射规则（等比例、居中、不出界）：
  归一化 x 乘帧宽、y 乘帧高先还原到源像素，再用同一个缩放系数映射到画布。
  缩放系数取「人体可见点包围盒刚好放进内边距」的值，包围盒中心对画布中心；
  对缩放与中心做轻微 EMA 平滑，并每帧以 fit 值为上限夹紧、越界时平移回框内，
  保证任何一帧的骨架都不超出画布、不变形。
"""
from __future__ import annotations

import os
import sys

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import skeleton  # noqa: E402

# 与 theme 的深色双视图配色保持一致
CANVAS_BG = QColor("#070C11")
TEXT_MUTED = QColor("#52677B")

# 骨骼连线：克制的青绿系；躯干与面部压暗，避免喧宾夺主
BONE_COLORS = {
    "left": QColor("#2DD4BF"),
    "right": QColor("#34D399"),
    "center": QColor("#6F8AA0"),
    "face": QColor("#2C3A47"),
}


def _group_map() -> dict[int, str]:
    """关键点 → 分组，与 skeleton 的绘制分组一致（后者连接覆盖前者）。"""
    mapping = {i: "center" for i in range(skeleton.NUM_LANDMARKS)}
    for a, b, group in skeleton.POSE_CONNECTIONS:
        mapping[a] = group
        mapping[b] = group
    return mapping


_POINT_GROUP = _group_map()


class FrameView(QWidget):
    """左侧原始画面：只画原始帧，不叠骨架、不叠 HUD。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("FrameView")
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._image: QImage | None = None
        self._placeholder = "等待画面"

    # ---------- 数据 ----------

    def set_image(self, image: QImage | None) -> None:
        self._image = image
        self._placeholder = ""
        self.update()

    def clear(self, text: str = "等待画面") -> None:
        self._image = None
        self._placeholder = text
        self.update()

    @property
    def has_image(self) -> bool:
        return self._image is not None and not self._image.isNull()

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.fillRect(self.rect(), CANVAS_BG)
        if self.has_image:
            image = self._image
            iw, ih = max(1, image.width()), max(1, image.height())
            width, height = max(1, self.width()), max(1, self.height())
            scale = min(width / iw, height / ih)
            dw, dh = iw * scale, ih * scale
            dx, dy = (width - dw) / 2.0, (height - dh) / 2.0
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawImage(QRectF(dx, dy, dw, dh), image)
            return
        painter.setPen(TEXT_MUTED)
        font = painter.font()
        font.setPointSize(11)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignCenter, self._placeholder)


class SkeletonCanvas(QWidget):
    """右侧骨骼画布：纯深色背景，仅关键点与连线，由真实关键点驱动。"""

    VIS_MIN = 0.5          # 与项目既定的可见度阈值一致
    _SMOOTH = 0.35         # 缩放/中心的 EMA 系数，压住逐帧抖动又不至于拖影

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SkeletonCanvas")
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pose: np.ndarray | None = None   # (33,4) 归一化 x,y,z,visibility
        self._frame_size = (0, 0)
        self._empty_text = "等待画面"
        self._smooth_scale: float | None = None
        self._smooth_center: np.ndarray | None = None

    # ---------- 数据接口 ----------

    def set_pose(self, landmarks, frame_w: int, frame_h: int) -> None:
        """设置当前帧关键点。landmarks 为 None 或没有可见点时进入空状态。"""
        if landmarks is None:
            self.set_empty("未检测到人体")
            return
        array = np.asarray(landmarks, dtype=np.float64)
        if array.shape != (skeleton.NUM_LANDMARKS, 4) or frame_w <= 0 or frame_h <= 0:
            self.set_empty("等待画面")
            return
        vis = array[:, 3]
        visible = (
            np.isfinite(vis) & (vis >= self.VIS_MIN)
            & np.isfinite(array[:, :2]).all(axis=1)
        )
        if not bool(visible.any()):
            self.set_empty("未检测到人体")
            return
        self._pose = array.copy()
        self._frame_size = (int(frame_w), int(frame_h))
        self._empty_text = ""
        self.update()

    def set_empty(self, text: str = "等待画面") -> None:
        """清空骨架并显示空状态：不保留上一帧姿态。"""
        self._pose = None
        self._empty_text = text
        self._smooth_scale = None
        self._smooth_center = None
        self.update()

    @property
    def has_pose(self) -> bool:
        return self._pose is not None

    @property
    def empty_text(self) -> str:
        return self._empty_text

    # ---------- 可见性过滤 ----------

    @classmethod
    def visible_edges(cls, landmarks, vis_min: float | None = None) -> list[tuple[int, int, str]]:
        """返回两端关键点都达到可见度阈值的骨骼边。

        只要任意一端可见度不足，这条边就不画——不拿低质量点硬连，
        否则遮挡的肢体被画成错位的线条，比缺一根线更误导。
        """
        if landmarks is None:
            return []
        threshold = cls.VIS_MIN if vis_min is None else float(vis_min)
        array = np.asarray(landmarks, dtype=np.float64)
        vis = array[:, 3]
        coords_ok = np.isfinite(array[:, :2]).all(axis=1)
        ok = np.isfinite(vis) & (vis >= threshold) & coords_ok
        return [(a, b, group) for a, b, group in skeleton.POSE_CONNECTIONS
                if ok[a] and ok[b]]

    # ---------- 映射 ----------

    def _transform(self, pts: np.ndarray, valid: np.ndarray) -> tuple[float, float, float]:
        """计算这一帧的 缩放 s、平移 (ox, oy)：画布坐标 = 源像素 * s + o。"""
        width, height = max(1, self.width()), max(1, self.height())
        fw, fh = self._frame_size
        xs, ys = pts[valid, 0], pts[valid, 1]
        x0, x1 = float(xs.min()), float(xs.max())
        y0, y1 = float(ys.min()), float(ys.max())
        bw, bh = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)

        pad = max(26.0, min(width, height) * 0.07)
        inner_w = max(1.0, width - 2.0 * pad)
        inner_h = max(1.0, height - 2.0 * pad)

        # 以「整帧等比铺进画布」的比例为基准，限制放大幅度：
        # 只露出头部时包围盒很小，不设上限会把脸放大到占满画布
        s_frame = min(inner_w / fw, inner_h / fh)
        s_fit = min(inner_w / bw, inner_h / bh)
        s_target = min(s_fit, s_frame * 3.2)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0

        if self._smooth_scale is None or self._smooth_center is None:
            self._smooth_scale = s_target
            self._smooth_center = np.array([cx, cy], dtype=np.float64)
        else:
            k = self._SMOOTH
            self._smooth_scale += (s_target - self._smooth_scale) * k
            self._smooth_center += (np.array([cx, cy], dtype=np.float64)
                                    - self._smooth_center) * k

        # 平滑值滞后时不能大于当前帧可容纳的比例，否则会越界
        scale = float(min(self._smooth_scale, s_fit))
        if not np.isfinite(scale) or scale <= 0:
            scale = float(s_target)
        ox = width / 2.0 - float(self._smooth_center[0]) * scale
        oy = height / 2.0 - float(self._smooth_center[1]) * scale

        # 最后一道保险：把包围盒夹回内边距以内
        mx0, mx1 = x0 * scale + ox, x1 * scale + ox
        my0, my1 = y0 * scale + oy, y1 * scale + oy
        if mx0 < pad:
            ox += pad - mx0
        if mx1 > width - pad:
            ox -= mx1 - (width - pad)
        if my0 < pad:
            oy += pad - my0
        if my1 > height - pad:
            oy -= my1 - (height - pad)
        return scale, ox, oy

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.fillRect(self.rect(), CANVAS_BG)

        if self._pose is None:
            self._paint_empty(painter)
            return

        width, height = max(1, self.width()), max(1, self.height())
        fw, fh = self._frame_size
        pose = self._pose
        vis = pose[:, 3]
        pts = pose[:, :2] * np.array([fw, fh], dtype=np.float64)
        valid = (
            np.isfinite(vis) & (vis >= self.VIS_MIN)
            & np.isfinite(pts).all(axis=1)
        )
        if not bool(valid.any()):
            self._paint_empty(painter)
            return

        scale, ox, oy = self._transform(pts, valid)

        def mapped(index: int) -> QPointF:
            return QPointF(pts[index, 0] * scale + ox, pts[index, 1] * scale + oy)

        # 线段
        line_w = max(2.0, min(4.4, min(width, height) / 150.0))
        for a, b, group in self.visible_edges(pose, self.VIS_MIN):
            if group == "face":
                pen = QPen(BONE_COLORS["face"], max(1.2, line_w * 0.5))
                pen.setColor(QColor(44, 58, 71, 150))
            else:
                pen = QPen(BONE_COLORS[group], line_w)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(mapped(a), mapped(b))

        # 关节点：可见度越高越亮、越大；低可见度点缩小变暗，不画成实心大圆
        base = min(width, height) / 420.0
        for index in range(len(pose)):
            if not valid[index]:
                continue
            v = float(np.clip(vis[index], 0.0, 1.0))
            group = _POINT_GROUP.get(index, "center")
            color = BONE_COLORS[group]
            x, y = pts[index, 0] * scale + ox, pts[index, 1] * scale + oy
            radius = (2.1 + 2.5 * v) * max(0.85, base)
            alpha = int(110 + 130 * v)
            if group == "face":
                radius *= 0.72
                alpha = int(70 + 90 * v)

            painter.setPen(QPen(QColor(color.red(), color.green(), color.blue(),
                                       min(255, alpha + 40)), max(1.0, line_w * 0.32)))
            painter.setBrush(QBrush(QColor(8, 15, 21, 235)))
            painter.drawEllipse(QPointF(x, y), radius, radius)

            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(
                min(255, color.red() + 40), min(255, color.green() + 25),
                min(255, color.blue() + 20), alpha)))
            inner = max(1.0, radius * 0.48)
            painter.drawEllipse(QPointF(x, y), inner, inner)

    def _paint_empty(self, painter: QPainter) -> None:
        painter.setPen(TEXT_MUTED)
        font = painter.font()
        font.setPointSize(11)
        font.setWeight(QFont.Medium)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignCenter, self._empty_text or "等待画面")
