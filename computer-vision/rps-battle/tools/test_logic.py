"""逻辑单测：手势判定分支 + 胜负判定矩阵。

用合成关键点模拟三种手势，验证 classify 的判定规则。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rps import vision, game


class P:
    def __init__(self, x, y):
        self.x, self.y = x, y


def build(fingers):
    """fingers: 长度为 4 的布尔序列，对应 食指/中指/无名指/小指 是否伸出。"""
    pts = [None] * 21
    pts[0] = P(0.50, 0.88)                     # wrist
    xs = {5: 0.40, 9: 0.50, 13: 0.60, 17: 0.70}
    joints = {5: (6, 7, 8), 9: (10, 11, 12), 13: (14, 15, 16), 17: (18, 19, 20)}
    for i, (mcp, chain) in enumerate(joints.items()):
        x = xs[mcp]
        pts[mcp] = P(x, 0.52)
        pip, dip, tip = chain
        pts[pip] = P(x, 0.46)
        if fingers[i]:
            pts[dip] = P(x, 0.34)
            pts[tip] = P(x, 0.20)              # 伸展：指尖远离手腕
        else:
            pts[dip] = P(x, 0.60)
            pts[tip] = P(x, 0.62)              # 弯曲：指尖折回掌心
    pts[1], pts[2], pts[3], pts[4] = P(0.36, 0.80), P(0.32, 0.72), P(0.32, 0.66), P(0.32, 0.62)
    return pts


def main() -> int:
    cases = [
        ([False, False, False, False], vision.ROCK, "石头"),
        ([True, True, False, False], vision.SCISSORS, "剪刀"),
        ([True, True, True, True], vision.PAPER, "布"),
        ([True, False, False, False], vision.NONE, "单指不算出手"),
        ([True, True, True, False], vision.NONE, "三指不算出手"),
    ]
    fail = 0
    print("手势判定：")
    for fingers, want, desc in cases:
        pts = build(fingers)
        scale = max(vision._dist(pts[0], pts[12]), 1e-6)
        got = vision.classify(pts, scale)
        ok = got == want
        fail += 0 if ok else 1
        print(f"  {'PASS' if ok else 'FAIL'}  {desc:12s} 期望 {want:8s} 实得 {got}")

    print("\n胜负矩阵：")
    table = [
        (vision.ROCK, vision.SCISSORS, "a"),
        (vision.SCISSORS, vision.PAPER, "a"),
        (vision.PAPER, vision.ROCK, "a"),
        (vision.SCISSORS, vision.ROCK, "b"),
        (vision.ROCK, vision.ROCK, "draw"),
        (vision.NONE, vision.ROCK, "b"),
        (vision.ROCK, vision.NONE, "a"),
        (vision.NONE, vision.NONE, "void"),
    ]
    for a, b, want in table:
        got = game.judge(a, b)
        ok = got == want
        fail += 0 if ok else 1
        print(f"  {'PASS' if ok else 'FAIL'}  {a:9s} vs {b:9s} → {got} (期望 {want})")

    print(f"\n失败项 {fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
