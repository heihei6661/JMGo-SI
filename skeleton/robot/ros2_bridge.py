# -*- coding: utf-8 -*-
"""ros2_bridge.py —— 把 ROS2 话题接到本框架的空间层（骨架，无 rclpy 也能导入）。

话题约定（真机按实际改）：
  /camera/depth/image_rect_raw   深度图
  /camera/color/image_raw        彩色图（检测用）
  /scan                          激光
  /odom                          里程计
  /tf /tf_static                 坐标树
  /map                           地图（可选，Nav2 用）

没有 rclpy 时：available() = False，start() 明确抛错，不假装能用。
"""
import importlib.util

TOPICS = {
    "depth": "/camera/depth/image_rect_raw",
    "color": "/camera/color/image_raw",
    "scan": "/scan",
    "odom": "/odom",
    "tf": "/tf",
    "tf_static": "/tf_static",
    "map": "/map",
}


def available():
    return importlib.util.find_spec("rclpy") is not None


def describe():
    return {"available": available(),
            "topics": dict(TOPICS),
            "note": ("未安装 rclpy：只能跑仿真空间层（tf/slam/nav/scene3d）"
                     if not available() else "rclpy 可用，可接真机话题")}


class Ros2Spatial:
    """把话题灌进 spatial.Spatial；这里只做接线，不做算法。"""

    def __init__(self, spatial, node_name="robot_spatial"):
        self.spatial = spatial
        self.node_name = node_name
        self.node = None

    def start(self):
        if not available():
            raise RuntimeError("没有 rclpy：装 ROS2 后再用；仿真请直接用 spatial.Spatial")
        import rclpy
        from rclpy.node import Node
        rclpy.init()
        self.node = Node(self.node_name)
        return self.node

    def stop(self):
        if self.node is not None:
            self.node.destroy_node()
            self.node = None


def demonstrate():
    print("== ROS2 接线：四题（判据考前冻结） ==")
    ok = []
    d = describe()
    ok.append(set(d) == {"available", "topics", "note"})
    print(f"① describe → available={d['available']}")
    ok.append(d["topics"]["scan"] == "/scan" and d["topics"]["depth"].startswith("/camera"))
    print(f"② 话题 → scan={d['topics']['scan']} depth={d['topics']['depth']}")
    ok.append(len(set(d["topics"].values())) == len(d["topics"]))
    print(f"③ 话题不重复 → {len(set(d['topics'].values()))}/{len(d['topics'])}")

    if available():
        ok.append(True)
        print("④ rclpy 可用 → 可真机接线")
    else:
        try:
            Ros2Spatial(None).start()
            ok.append(False)
            print("④ 无 rclpy → 应该抛错，但没抛")
        except RuntimeError:
            ok.append(True)
            print("④ 无 rclpy → 明确抛错（不假装能用）")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
