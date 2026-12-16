"""实时分析页：左右双视图（原始画面 + 骨骼姿态）。

左：原始画面（本机摄像头 / 手机网络流 / 本地视频文件），不做叠加；
右：SkeletonCanvas，纯深色背景，仅用同一帧的 33 个关键点绘制骨架。

上方为统一的信息条（动作名称、完成次数、识别置信度、当前识别状态、角度、
均分、最近一次），下方是逐次记录；右侧骨骼区域保持极简。

运行中的评分是在线估计（因果平滑、末段未完成），停表时用缓存的关键点
走离线链路复算——最终数字与「单段分析」页一致。

帧同步：左侧原始帧与右侧关键点来自 LiveWorker 的同一次 analyzer.step(frame)，
界面在同一个 _on_frame 回调里同时刷新两侧，没有第二套推理。
视频文件模式支持暂停/继续：暂停时不取帧、不推进分析，两侧停在当前帧；
切换来源或重新选择文件时清空旧画面与骨架，防止残留。
"""

from __future__ import annotations

import os
import socket
import sys
import time

import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import counter as counter_module  # noqa: E402
import quality as quality_module  # noqa: E402
from gui import theme  # noqa: E402
from gui.live_worker import LiveWorker, open_stream  # noqa: E402
from gui.page_analyse import VIDEO_FILTER  # noqa: E402
from gui.pose_views import FrameView, SkeletonCanvas  # noqa: E402

STATE_ZH = {
    counter_module.STATE_UNKNOWN: "未检测",
    counter_module.STATE_UP: "站立",
    counter_module.STATE_DOWN: "动作中",
}

STREAM_PREFIXES = ("http://", "https://", "rtsp://")


def local_ip() -> str:
    """取本机在局域网里的地址，供手机端填写。

    用 UDP socket「连」一个外网地址但不真正发包，内核只会选路并回填本地
    网卡地址，不产生流量；断网时该调用会抛异常，退回 127.0.0.1。
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


class LivePage(QWidget):
    """实时分析：左侧原始画面，右侧骨骼姿态。"""

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("LivePage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(theme.live_stylesheet())

        self.worker: LiveWorker | None = None
        self._last_image = None
        self._last_index = -1
        self._run_kind = ""
        self._record_path = ""
        self._seconds = 0.0
        self._frames = 0
        self._rep_snapshot: tuple | None = None
        self._build()
        self._sync_source()

    # ---------------------------------------------------------------- 布局

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 14, 20, 12)
        outer.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(12)
        title = QLabel("实时姿态识别")
        title.setObjectName("LiveTitle")
        hint = QLabel("左：原始画面　·　右：同一帧关键点驱动的骨骼视图")
        hint.setObjectName("LiveHint")
        head.addWidget(title)
        head.addWidget(hint)
        head.addStretch(1)
        outer.addLayout(head)

        outer.addWidget(self._toolbar())
        outer.addWidget(self._info_strip())
        outer.addWidget(self._dual_view(), 1)
        outer.addWidget(self._foot())

    def _toolbar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("LiveBar")
        box = QVBoxLayout(frame)
        box.setContentsMargins(0, 0, 0, 8)
        box.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)

        def lab(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("ToolLabel")
            return label

        # 来源
        row1.addWidget(lab("来源"))
        self.source_combo = QComboBox()
        self.source_combo.addItem("本机摄像头", "camera")
        self.source_combo.addItem("手机摄像头（网络流）", "stream")
        self.source_combo.addItem("视频文件", "video")
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        row1.addWidget(self.source_combo)

        # 摄像头设备序号
        self.device_label = lab("设备")
        row1.addWidget(self.device_label)
        self.device_spin = QSpinBox()
        self.device_spin.setRange(0, 5)
        self.device_spin.setFixedWidth(54)
        row1.addWidget(self.device_spin)

        # 本地视频文件
        self.video_row = QWidget()
        vr = QHBoxLayout(self.video_row)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(6)
        vr.addWidget(lab("视频"))
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择本地视频文件（英文路径）")
        vr.addWidget(self.path_edit, 1)
        self.browse_button = QPushButton("浏览…")
        self.browse_button.clicked.connect(self._pick_file)
        vr.addWidget(self.browse_button)
        row1.addWidget(self.video_row, 1)

        # 手机摄像头网络流
        self.stream_row = QWidget()
        sr = QHBoxLayout(self.stream_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(6)
        sr.addWidget(lab("手机流地址"))
        self.stream_edit = QLineEdit()
        self.stream_edit.setPlaceholderText(
            f"http://{local_ip()}:8080/video　或　rtsp://<手机IP>:8080/h264_pcm.sdp"
        )
        self.stream_edit.setToolTip(
            "手机与电脑连同一 Wi-Fi：Android 装 IP Webcam 点 Start server 后填 "
            "http://<手机IP>:8080/video；iOS 装 Irium / EpocCam。"
        )
        sr.addWidget(self.stream_edit, 1)
        self.test_button = QPushButton("测试连接")
        self.test_button.setToolTip("先连一次确认地址可用，再点开始")
        self.test_button.clicked.connect(self._test_stream)
        sr.addWidget(self.test_button)
        row1.addWidget(self.stream_row, 1)

        row1.addSpacing(4)
        row1.addWidget(lab("动作"))
        self.exercise_combo = QComboBox()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        self.exercise_combo.setMinimumWidth(96)
        index = self.exercise_combo.findData(self.ctx.default_config_path())
        if index >= 0:
            self.exercise_combo.setCurrentIndex(index)
        row1.addWidget(self.exercise_combo)
        box.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.adaptive_check = QCheckBox("自适应阈值")
        self.adaptive_check.setToolTip("按已到达的数据估计阈值；前约 1 秒用配置里的固定阈值")
        row2.addWidget(self.adaptive_check)

        self.record_check = QCheckBox("录像")
        self.record_check.setChecked(True)
        self.record_check.setToolTip("把带叠加信息的画面存为 mp4，放在 data/processed/gui/")
        row2.addWidget(self.record_check)
        row2.addStretch(1)

        self.start_button = QPushButton("开始")
        self.start_button.setObjectName("Primary")
        self.start_button.clicked.connect(self._start)
        row2.addWidget(self.start_button)

        self.pause_button = QPushButton("暂停")
        self.pause_button.setEnabled(False)
        self.pause_button.setToolTip("仅视频文件模式支持暂停/继续，暂停时两侧画面保持当前帧")
        self.pause_button.clicked.connect(self._toggle_pause)
        row2.addWidget(self.pause_button)

        self.stop_button = QPushButton("停止")
        self.stop_button.setEnabled(False)
        self.stop_button.setToolTip("结束本次实时识别并汇总结果")
        self.stop_button.clicked.connect(self._stop)
        row2.addWidget(self.stop_button)
        box.addLayout(row2)

        self.path_edit.textEdited.connect(self._on_path_edited)

        self.status = QLabel("就绪")
        self.status.setObjectName("LiveStatus")
        box.addWidget(self.status)
        return frame

    def _info_strip(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("LiveInfo")
        frame.setFixedHeight(58)
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 7, 16, 7)
        row.setSpacing(0)

        specs = [
            ("动作名称", "InfoValue"),
            ("完成次数", "InfoCount"),
            ("识别置信度", "InfoValue"),
            ("当前识别状态", "InfoValue"),
            ("当前角度", "InfoValue"),
            ("平均分", "InfoValue"),
            ("最近一次", "InfoValueSmall"),
        ]
        self.info_values: dict[str, QLabel] = {}
        for i, (name, style_name) in enumerate(specs):
            if i:
                sep = QFrame()
                sep.setObjectName("InfoSep")
                sep.setFixedWidth(1)
                row.addSpacing(16)
                row.addWidget(sep)
                row.addSpacing(16)
            cell = QVBoxLayout()
            cell.setSpacing(1)
            caption = QLabel(name)
            caption.setObjectName("InfoLabel")
            value = QLabel("—")
            value.setObjectName(style_name)
            cell.addWidget(caption)
            cell.addWidget(value)
            row.addLayout(cell)
            self.info_values[name] = value
        row.addStretch(1)
        self.info_values["动作名称"].setText(self.exercise_combo.currentText())
        self.info_values["完成次数"].setText("0")
        return frame

    def _dual_view(self) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        # 左：原始画面
        left = QFrame()
        left.setObjectName("LivePanel")
        left.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(12, 10, 12, 12)
        lv.setSpacing(8)
        lh = QHBoxLayout()
        lh.setSpacing(8)
        lt = QLabel("原始画面")
        lt.setObjectName("PanelTitle")
        self.left_meta = QLabel("")
        self.left_meta.setObjectName("PanelMeta")
        lh.addWidget(lt)
        lh.addStretch(1)
        lh.addWidget(self.left_meta)
        lv.addLayout(lh)
        self.view = FrameView()
        lv.addWidget(self.view, 1)
        row.addWidget(left, 1)

        # 右：骨骼姿态
        right = QFrame()
        right.setObjectName("LivePanel")
        right.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        rv = QVBoxLayout(right)
        rv.setContentsMargins(12, 10, 12, 12)
        rv.setSpacing(8)
        rh = QHBoxLayout()
        rh.setSpacing(8)
        rt = QLabel("骨骼姿态")
        rt.setObjectName("PanelTitle")
        self.right_meta = QLabel("33 关键点 · 可见度 ≥ 0.5")
        self.right_meta.setObjectName("PanelMeta")
        rh.addWidget(rt)
        rh.addStretch(1)
        rh.addWidget(self.right_meta)
        rv.addLayout(rh)
        self.skeleton = SkeletonCanvas()
        rv.addWidget(self.skeleton, 1)
        row.addWidget(right, 1)

        return holder

    def _foot(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("LiveFoot")
        v = QVBoxLayout(frame)
        v.setContentsMargins(14, 8, 14, 8)
        v.setSpacing(6)

        head = QHBoxLayout()
        caption = QLabel("逐次记录")
        caption.setObjectName("FootTitle")
        self.tip = QLabel("")
        self.tip.setObjectName("LiveHint")
        head.addWidget(caption)
        head.addSpacing(12)
        head.addWidget(self.tip, 1)
        v.addLayout(head)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["次", "分数", "等级"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setFixedHeight(88)
        v.addWidget(self.table)
        return frame

    # ---------------------------------------------------------------- 交互

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择视频", self.ctx.root, VIDEO_FILTER)
        if path:
            self.load_video(path)

    def load_video(self, path: str) -> None:
        """填入视频路径；若当前未在运行，同时清空旧画面与骨架，防止残留。"""
        self.path_edit.setText(path)
        running = self.worker is not None and self.worker.isRunning()
        if not running:
            self._reset_views("等待开始")

    def _on_path_edited(self, _text: str) -> None:
        """手动改动视频路径也算切换素材：未运行时清掉旧画面与骨架。"""
        running = self.worker is not None and self.worker.isRunning()
        if not running:
            self._reset_views("等待开始")

    def _on_source_changed(self) -> None:
        """切换来源：同步控件可见性，未运行时清空旧画面与骨架。"""
        self._sync_source()
        running = self.worker is not None and self.worker.isRunning()
        if not running:
            self._reset_views("等待画面")

    def _sync_source(self) -> None:
        kind = self.source_combo.currentData()
        is_video = kind == "video"
        is_stream = kind == "stream"
        is_cam = kind == "camera"
        self.video_row.setVisible(is_video)
        self.stream_row.setVisible(is_stream)
        self.device_label.setVisible(is_cam)
        self.device_spin.setVisible(is_cam)
        running = self.worker is not None and self.worker.isRunning()
        self.device_spin.setEnabled(is_cam and not running)

    def _test_stream(self) -> None:
        """连一次网络流，读到一帧就说明地址可用。"""
        url = self.stream_edit.text().strip()
        if not url.lower().startswith(STREAM_PREFIXES):
            self.status.setText("地址需以 http:// 或 rtsp:// 开头")
            return

        cap = None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.status.setText("正在连接…")
            QApplication.processEvents()
            started = time.perf_counter()
            cap = open_stream(url)
            if not cap.isOpened():
                self.status.setText(
                    "连不上。检查三点：手机与电脑同一 Wi-Fi、"
                    "手机 App 已点开始推流、地址与端口没抄错。"
                )
                return
            ok, frame = cap.read()
            if not ok or frame is None:
                self.status.setText(
                    "地址能打开但暂时读不到画面：手机端可能还在缓冲，等一两秒再试。"
                )
                return
            height, width = frame.shape[:2]
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
            cost = (time.perf_counter() - started) * 1000
            fps_text = f"{fps:.0f} fps" if fps > 1 else "未知（MJPEG 流常报 0）"
            self.status.setText(
                f"连接成功：{width}×{height}，源帧率 {fps_text}，"
                f"首帧用时 {cost:.0f} ms。可以点「开始」了。"
            )
        finally:
            if cap is not None:
                cap.release()
            QApplication.restoreOverrideCursor()

    def on_show(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        current = self.exercise_combo.currentData()
        self.exercise_combo.clear()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        index = self.exercise_combo.findData(current) if current else -1
        if index < 0:
            index = self.exercise_combo.findData(self.ctx.default_config_path())
        if index >= 0:
            self.exercise_combo.setCurrentIndex(index)

    # ---------------------------------------------------------------- 运行控制

    def _reset_views(self, text: str = "等待画面") -> None:
        """清空左右两侧的显示内容（无旧骨架、无旧画面残留）。"""
        self.view.clear(text)
        self.skeleton.set_empty(text)
        self.left_meta.setText("")
        self._last_image = None
        self._last_index = -1

    def _reset_info(self) -> None:
        for key in self.info_values:
            self.info_values[key].setText("—")
        self.info_values["动作名称"].setText(self.exercise_combo.currentText())
        self.info_values["完成次数"].setText("0")
        self.info_values["当前识别状态"].setText("未检测")

    def _set_running(self, running: bool) -> None:
        for widget in (self.source_combo, self.exercise_combo, self.path_edit,
                       self.browse_button, self.stream_edit, self.test_button,
                       self.device_spin, self.adaptive_check, self.record_check):
            widget.setEnabled(not running)
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.pause_button.setEnabled(running and self._run_kind == "video")
        if not running:
            self.pause_button.setText("暂停")
        self._sync_source()

    def _start(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        config_path = self.exercise_combo.currentData()
        if not config_path:
            self.status.setText("没有可用的动作配置")
            return

        import config as config_module

        try:
            action_config = config_module.load_json(config_path)
        except Exception as exc:
            self.status.setText(f"配置读取失败：{type(exc).__name__}: {exc}")
            return

        kind = self.source_combo.currentData()
        if kind == "video":
            target = self.path_edit.text().strip()
            if not os.path.isfile(target):
                self.status.setText("请先选择一段存在的视频文件")
                return
        elif kind == "stream":
            target = self.stream_edit.text().strip()
            if not target.lower().startswith(STREAM_PREFIXES):
                self.status.setText("请填写 http:// 或 rtsp:// 开头的手机流地址")
                return
        else:
            target = int(self.device_spin.value())

        self._run_kind = kind
        self._record_path = ""
        if self.record_check.isChecked():
            stamp = time.strftime("%Y%m%d-%H%M%S")
            self._record_path = os.path.join(self.ctx.out_dir, f"live-{stamp}.mp4")

        self.table.setRowCount(0)
        self._rep_snapshot = None
        self.tip.setText("")
        self._reset_info()
        # 开始新的一次运行前先清空上一轮的画面与骨架
        self._reset_views("正在打开画面…")

        self.worker = LiveWorker(
            kind, target, action_config, self.ctx.pose_config(),
            adaptive=self.adaptive_check.isChecked(),
            record_path=self._record_path, parent=self,
        )
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.failed.connect(self._on_failure)
        self.worker.summary.connect(self._on_summary)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

        self._set_running(True)
        self.status.setText("正在启动…")

    def _toggle_pause(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            return
        if self._run_kind != "video":
            return
        if self.worker.is_paused:
            self.worker.resume()
            self.pause_button.setText("暂停")
            self.status.setText("已继续")
        else:
            self.worker.pause()
            self.pause_button.setText("继续")
            self.status.setText("已暂停　·　画面与骨架保持当前帧")

    def _stop(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.stop_button.setEnabled(False)
            self.pause_button.setEnabled(False)
            self.status.setText("正在停止并汇总…")
            self.worker.stop()

    # ---------------------------------------------------------------- 回调

    def _on_frame(self, image, state) -> None:
        # 左：同一帧的原始画面；右：同一帧关键点 → 骨架
        self._last_image = image
        self._last_index = int(state.index)
        self.view.set_image(image)
        self.skeleton.set_pose(state.landmarks, state.width, state.height)

        if state.width and state.height:
            source = {"camera": "摄像头", "stream": "网络流", "video": "视频文件"}.get(
                self.source_combo.currentData(), "")
            self.left_meta.setText(f"{source}　{state.width}×{state.height}")

        self.info_values["动作名称"].setText(self.exercise_combo.currentText())
        self.info_values["完成次数"].setText(str(state.count))
        conf = state.confidence
        self.info_values["识别置信度"].setText(
            "—" if not np.isfinite(conf) else f"{conf * 100:.0f}%"
        )
        self.info_values["当前识别状态"].setText(STATE_ZH.get(state.state, "—"))
        self.info_values["当前角度"].setText(
            "—" if not np.isfinite(state.angle) else f"{state.angle:.0f}°"
        )
        if np.isfinite(state.mean_score):
            self.info_values["平均分"].setText(f"{state.mean_score:.1f}")
        if np.isfinite(state.last_score):
            self.info_values["最近一次"].setText(
                f"{state.last_score:.1f}（{state.last_grade}）"
            )
        else:
            self.info_values["最近一次"].setText(state.last_grade or "—")
        self._sync_table(state.reps)

        self._seconds = state.time_s
        paused = self.worker is not None and self.worker.is_paused
        if paused:
            # 暂停瞬间可能还有一帧在途，抵达后不能把「已暂停」覆盖成运行中
            self.status.setText(
                f"已暂停　·　画面与骨架保持当前帧（第 {state.index + 1} 帧）"
            )
        else:
            self.status.setText(
                f"运行中　{STATE_ZH.get(state.state, '—')}　"
                f"{state.side or '-'} 侧　"
                f"阈值 {state.thresholds[0]:.0f}° / {state.thresholds[1]:.0f}°　"
                f"第 {state.index + 1} 帧"
            )

    def _on_failure(self, message: str) -> None:
        self.status.setText(f"实时分析失败：{message}")
        self.tip.setText(
            "连不上时：本机摄像头换个设备序号；手机流先点「测试连接」确认地址。"
        )
        self._reset_info()
        self._reset_views("无法打开画面")

    def _on_summary(self, payload: dict) -> None:
        report = payload.get("report")
        self._frames = int(payload.get("frames", 0))
        self._seconds = float(payload.get("seconds", 0.0))
        if report is None:
            return

        count = int(payload.get("count", 0))
        valid = len(report.valid_reps)
        scores = [r.score for r in report.valid_reps if np.isfinite(r.score)]
        mean_score = float(np.mean(scores)) if scores else float("nan")

        self.info_values["完成次数"].setText(str(count))
        self.info_values["平均分"].setText("—" if not scores else f"{mean_score:.1f}")
        self._fill_table(report)
        self.status.setText(
            f"已停止　计数 {count}　分段 {report.count}　有效 {valid}　"
            f"{self._frames} 帧 / {self._seconds:.1f} 秒"
        )
        self.tip.setText("结果已按离线链路复算，与「单段分析」同一口径。")
        if count > 0:
            self._save_record(count, int(report.count), valid, mean_score, report)
        else:
            self.tip.setText("本段未计到动作，未写入训练记录。")

    def _on_finished(self) -> None:
        self._set_running(False)
        if self._record_path and os.path.isfile(self._record_path):
            self.tip.setText(
                self.tip.text() + f"\n录像：{os.path.basename(self._record_path)}"
            )

    # ---------------------------------------------------------------- 结果

    def _fill_table(self, report) -> None:
        self.table.setRowCount(len(report.reps))
        for row, rep in enumerate(report.reps):
            cells = [
                str(rep.index),
                "—" if not np.isfinite(rep.score) else f"{rep.score:.1f}",
                quality_module.GRADE_LABELS_ZH.get(rep.grade, rep.grade),
            ]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, column, item)

    def _sync_table(self, reps) -> None:
        """运行中只填已完成的次；内容未变则不重绘，避免逐帧刷新。"""
        snapshot = tuple(
            (int(index), None if not np.isfinite(score) else round(float(score), 1),
             str(grade))
            for index, score, grade in reps
        )
        if snapshot == self._rep_snapshot:
            return
        self._rep_snapshot = snapshot
        self.table.setRowCount(len(snapshot))
        for row, (index, score, grade) in enumerate(snapshot):
            cells = [str(index), "—" if score is None else f"{score:.1f}", grade]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, column, item)

    def _save_record(self, counted: int, segments: int, valid: int,
                     mean_score: float, report) -> None:
        try:
            import config as config_module

            action_config = config_module.load_json(self.exercise_combo.currentData())
            kind = self.source_combo.currentData()
            if kind == "camera":
                name = "摄像头 %d" % self.device_spin.value()
            elif kind == "stream":
                name = "手机流 " + self.stream_edit.text().strip()
            else:
                name = os.path.basename(self.path_edit.text())
            self.ctx.store.add_session(
                video_name=f"实时·{name}",
                video_path=self._record_path or name,
                exercise=str(action_config.get("exercise", "")),
                display_name=self.exercise_combo.currentText(),
                adaptive=self.adaptive_check.isChecked(),
                count=counted, segments=segments, valid_reps=valid,
                mean_score=None if not np.isfinite(mean_score) else float(mean_score),
                fps=None, frames=self._frames,
                reps=[rep.as_row() for rep in report.reps],
            )
        except Exception as exc:
            self.tip.setText(f"结果已显示，但写入训练记录失败：{type(exc).__name__}: {exc}")
