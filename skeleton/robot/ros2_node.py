# -*- coding: utf-8 -*-
"""ros2_node.py —— ROS2 桥接骨架（P0，可选）。

没有 rclpy 时**如实报不可用**，不假装能连（仿真/单测不受影响）。
有 rclpy 时，在 `build_node()` 里把技能映射到 action/topic：
    navigate → Nav2 NavigateToPose
    pick/place → 自定义 FollowJointTrajectory / GripperCommand
本文件只给边界与骨架，具体话题名按你的机器人改。

用法：
    python3 robot/ros2_node.py --check      # 检查环境（不需要 ROS 也能跑）
    python3 robot/ros2_node.py --run        # 有 rclpy 时启动（骨架）
"""
from __future__ import annotations

import importlib.util
import sys


def available() -> bool:
    return importlib.util.find_spec("rclpy") is not None


def build_node():
    """只有 rclpy 可用时才定义节点；返回 (node, executor) 或抛 RuntimeError。"""
    if not available():
        raise RuntimeError("未安装 rclpy：请先 source ROS2 环境")
    import rclpy  # type: ignore
    from rclpy.node import Node  # type: ignore

    class SandboxBridge(Node):  # pragma: no cover - 需要 ROS2 环境
        def __init__(self) -> None:
            super().__init__("lingshu_bridge")
            self.declare_parameter("cmd_topic", "/lingshu/cmd")
            # TODO(按机型): 订阅 joint_states/odom/scan；把 execute(skill, params)
            #   映射到 action client（Nav2 / FollowJointTrajectory / GripperCommand）。
            self.get_logger().info("lingshu bridge up（骨架：尚未映射技能）")

    rclpy.init()
    return SandboxBridge(), rclpy


def main(argv: list[str]) -> int:
    if "--check" in argv:
        print("rclpy 已安装" if available() else "rclpy 未安装（ROS2 适配不可用；仿真可跑）")
        return 0
    if "--run" in argv:
        try:
            node, rclpy = build_node()
        except RuntimeError as e:
            print(str(e))
            return 2
        try:
            rclpy.spin(node)  # pragma: no cover
        finally:
            node.destroy_node()
            rclpy.shutdown()
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    print("== ROS2 桥接：环境检查 ==")
    rc = main(sys.argv[1:])
    print("PASS 1/1" if rc == 0 else "FAIL")
    raise SystemExit(rc)
