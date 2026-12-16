# ══════════════════════════════════════════════════════════════════════════
#  第 1 讲 · 感知层 —— pose_estimator.py
#
#  一句话：一帧图进去，33 个关键点出来。整个项目的输入边界就在这里。
#
#  这个文件只有 88 行，但它承担了一个架构职责：
#      **把 MediaPipe 的 protobuf 结构挡在门外。**
#
#      上层（features、counter、quality）拿到的永远是 (33,4) 的 numpy 数组，
#      不知道也不关心底层是 mp.solutions.pose 还是 Tasks API。
#      所以将来换姿态估计库（比如换成 RTMPose），只要重写这一个文件，
#      其余二十几个文件一行都不用改。这是「可替换性」最省事的一种做法。
#
#  33 个关键点是谁？常用的几个（编号是 MediaPipe 的固定定义）：
#      0  鼻        11/12  左右肩      23/24  左右髋
#      13/14 左右肘  15/16  左右腕      25/26  左右膝
#      27/28 左右踝  29/30  左右脚跟    31/32  左右脚尖
#      本项目用到的就是 肩、肘、腕、髋、膝、踝、脚尖 这几组。
#
#  读的顺序：__init__ → process()（核心三行）
# ══════════════════════════════════════════════════════════════════════════

"""33 点姿态估计封装。

对外只暴露 (33, 4) 的 numpy 数组（x, y, z, visibility），隐藏
mp.solutions 的 protobuf 结构——上层模块因此不依赖 mediapipe 的具体
API 形态。若将来换成 Tasks API 或别的姿态估计库，只需替换本文件。

坐标约定：x、y 为归一化图像坐标（0~1，y 向下），
z 为相对深度（以髋部为基准的相对值，量纲与 x 近似），
visibility 为可见度置信度（0~1）。
"""

from __future__ import annotations

import cv2
import numpy as np

import mediapipe as mp


class PoseEstimator:
    """封装 mp.solutions.pose.Pose。

    model_complexity: 0=lite, 1=full, 2=heavy。
    本机 mediapipe 0.10.21 三档均可用，是「精度—速度」对比实验的变量。

    ★ 注意版本：本项目锁定 mediapipe 0.10.21，用的是**旧版 solutions API**。
      mediapipe 1.x 已经把 mediapipe.solutions 删掉了，
      网上大量教程还在用 mp.solutions.pose，照抄到 1.x 上会直接 ImportError。
      选旧版而不选新版，是因为教程与报错资料多得多——这是降风险的取舍，
      代价是版本被锁死，不能随便升级。
    """

    NUM_LANDMARKS = 33

    def __init__(
        self,
        model_complexity: int = 1,
        smooth_landmarks: bool = True,
        enable_segmentation: bool = False,
        min_detection_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
        static_image_mode: bool = False,
    ) -> None:
        """
        model_complexity        0=lite / 1=full / 2=heavy。默认 full：
                                本机实测 full 档约 23~25 ms/帧，够实时；lite 更快但关节点更飘
        smooth_landmarks        MediaPipe 自带的时序平滑。注意它只在视频流模式下有意义，
                                而且和本项目的两层平滑不冲突——这里是关键点层，后面是角度层
        enable_segmentation     人体分割遮罩。本项目不用，开着会明显变慢
        min_detection_confidence 检测阈值。调高更严格，可能漏检；0.5 是官方默认
        min_tracking_confidence  跟踪阈值。用于帧间跟踪，同样 0.5 起步
        static_image_mode       静态图模式。False 表示当视频流处理，
                                会启用跟踪（更快更稳）；单张图片才设 True
        """
        self.model_complexity = model_complexity
        self._pose = mp.solutions.pose.Pose(
            static_image_mode=static_image_mode,
            model_complexity=model_complexity,
            smooth_landmarks=smooth_landmarks,
            enable_segmentation=enable_segmentation,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
        )

    @classmethod
    def from_config(cls, config: dict) -> "PoseEstimator":
        """从 configs/pose.json 构造。配置里没写的项走 __init__ 的默认值。"""
        return cls(
            model_complexity=int(config.get("model_complexity", 1)),
            smooth_landmarks=bool(config.get("smooth_landmarks", True)),
            enable_segmentation=bool(config.get("enable_segmentation", False)),
            min_detection_confidence=float(config.get("min_detection_confidence", 0.5)),
            min_tracking_confidence=float(config.get("min_tracking_confidence", 0.5)),
        )

    def process(self, frame_bgr: np.ndarray) -> np.ndarray | None:
        """处理一帧 BGR 图像。

        返回 (33, 4) float32 数组；未检出人体时返回 None。
        注意：None 与「全零数组」含义不同——全零是检测到但坐标退化，
        上层应分别处理，不可混用同一套判据。

        ★ 这个方法只有三步，但第一步是必须的：
          MediaPipe 要 RGB，OpenCV 读进来的是 BGR。不转就会把颜色通道搞反，
          肤色与背景的对比关系变了，检测精度会明显下降——而且不会报错，
          只会「感觉不太准」，属于最难查的一类问题。
        """
        # ① BGR → RGB。这是 OpenCV 与 MediaPipe 的约定差异，不是可选优化。
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

        # ② 标记为只读。MediaPipe 内部会把数组转成它自己的对象，
        #    置只读可以避免它误改我们传进去的数据（也省一次复制）。
        rgb.flags.writeable = False

        results = self._pose.process(rgb)

        # ③ 没检测到人：返回 None，而不是全零数组。
        #    全零数组会被下游当作「人蹲到了 0°」，是最坏的一种错误。
        if results.pose_landmarks is None:
            return None

        # ④ protobuf → numpy。这一步是「挡在门外」的具体实现：
        #    上层只见到 (33,4) 的数组，见不到 mediapipe 的类型。
        landmarks = results.pose_landmarks.landmark
        out = np.zeros((self.NUM_LANDMARKS, 4), dtype=np.float32)
        count = min(len(landmarks), self.NUM_LANDMARKS)   # 防御：不同版本点数可能不同
        for i in range(count):
            lm = landmarks[i]
            out[i] = (lm.x, lm.y, lm.z, lm.visibility)
        return out

    def close(self) -> None:
        """释放 MediaPipe 占用的资源。

        不释放的后果：连续跑几十段视频时，每段都留一个实例，
        内存会一路涨上去，最后在某一批中途崩掉。
        """
        if self._pose is not None:
            self._pose.close()
            self._pose = None

    def __enter__(self) -> "PoseEstimator":
        """支持 with 写法：with PoseEstimator() as est: ... 退出时自动 close。"""
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()


# ══════════════════════════════════════════════════════════════════════════
#  这个文件的「为什么」速答
#
#  Q：为什么用 MediaPipe，不用 OpenPose / YOLO-Pose / RTMPose？
#  A：三条理由，按权重排：
#     1. CPU 上就能跑（本项目不要求显卡），OpenPose 基本要靠 GPU；
#     2. 单帧 23~25 ms，实时够用；
#     3. 安装简单、文档多，课程项目要的是能跑通、能解释，
#        不是刷 SOTA。
#     同时承认短板：GitHub 上做得最好的同类项目（Good-GYM 那一类）
#     用的是 RTMPose + YOLOX 两段式，精度更高但部署重得多。
#     这一条已经写进报告的「局限」里。
#
#  Q：model_complexity 为什么选 1 而不是 0 或 2？
#  A：实测 0（lite）更快但抖动大，2（heavy）精度略好但慢一倍多。
#     1 是「够准且够快」的折中，三档都做过对比。
#
#  Q：为什么要做这层封装，直接调 mediapipe 不行吗？
#  A：直接调会让二十几个文件都依赖 mp 的类型。换库时全都要改。
#     封装之后，依赖被收在一个 88 行的文件里——这是「可替换性」的成本最低写法。
#
#  Q：smooth_landmarks 开着，为什么还要自己再做平滑？
#  A：MediaPipe 的平滑是**关键点坐标**上的，而且它的强度不可配。
#     本项目要平滑的是**角度序列**，并且窗口大小要能按动作调。
#     两层各管一样东西，不重复。
# ══════════════════════════════════════════════════════════════════════════
