# -*- coding: utf-8 -*-
"""tf.py —— 坐标树（谁在谁的坐标系里），平面 + 高度。

为什么需要：相机看到的东西在 camera 坐标系，要落到 base/map 才能用。
这里做的是一棵**有向树**：每条边一个变换 (x, y, z, theta)，查询时沿树找路径再复合。

约定：
  · 平面：x 前、y 左、theta 逆时针（弧度）；
  · 高度：z 向上（米）；
  · 只做刚体变换，不做标定估计（标定值来自 frames.py / 真机）。

不依赖 ROS：真机可用 `Ros2Tf` 把 /tf 灌进来（见 ros2_bridge.py）。
"""
import math

# 默认树（示例值，真机必须用实测标定覆盖）
DEFAULT_TREE = {
    ("map", "odom"): (0.0, 0.0, 0.0, 0.0),
    ("odom", "base_link"): (0.0, 0.0, 0.0, 0.0),
    ("base_link", "camera_link"): (0.32, 0.0, 0.35, 0.0),
    ("base_link", "laser_link"): (0.10, 0.0, 0.20, 0.0),
    ("base_link", "tool0"): (0.45, 0.0, 0.60, 0.0),
}


class TfTree:
    def __init__(self, edges=None):
        self.edges = dict(edges or DEFAULT_TREE)
        self._adj = {}
        # 约定：edges[(parent, child)] = T_parent_child（把 child 的点换到 parent）
        for (a, b), t in self.edges.items():
            self._adj.setdefault(b, []).append((a, t, False))       # child → parent
            self._adj.setdefault(a, []).append((b, _inverse(t), True))  # parent → child

    def frames(self):
        return sorted({f for e in self.edges for f in e})

    def set(self, parent, child, x, y, z=0.0, theta=0.0):
        self.edges[(parent, child)] = (float(x), float(y), float(z), float(theta))
        self.__init__(self.edges)
        return self

    def lookup(self, src, dst):
        """src → dst 的变换；不通返回 None。"""
        if src == dst:
            return (0.0, 0.0, 0.0, 0.0)
        seen = {src: (0.0, 0.0, 0.0, 0.0)}
        q = [src]
        while q:
            cur = q.pop(0)
            for nxt, t, _inv in self._adj.get(cur, []):
                if nxt in seen:
                    continue
                seen[nxt] = _compose(seen[cur], t)
                if nxt == dst:
                    return seen[nxt]
                q.append(nxt)
        return None

    def transform_point(self, src, dst, p):
        """把 src 坐标系的点 (x,y,z) 换到 dst。"""
        t = self.lookup(src, dst)
        if t is None:
            return None
        return _apply(t, p)


def _compose(a, b):
    ax, ay, az, at = a
    bx, by, bz, bt = b
    ca, sa = math.cos(at), math.sin(at)
    return (ax + ca * bx - sa * by, ay + sa * bx + ca * by,
            az + bz, at + bt)


def _inverse(t):
    x, y, z, th = t
    c, s = math.cos(th), math.sin(th)
    return (-c * x - s * y, s * x - c * y, -z, -th)


def _apply(t, p):
    x, y, z, th = t
    c, s = math.cos(th), math.sin(th)
    px, py, pz = p
    return (x + c * px - s * py, y + s * px + c * py, z + pz)


def round_pose(t, nd=6):
    return tuple(round(v, nd) for v in t)


def demonstrate():
    print("== 坐标树：九题（判据考前冻结） ==")
    ok = []
    tf = TfTree()

    ok.append(tf.lookup("base_link", "base_link") == (0.0, 0.0, 0.0, 0.0))
    print("① 自身 → 恒等")

    t = tf.lookup("camera_link", "base_link")
    ok.append(t is not None and abs(t[0] - 0.32) < 1e-9)
    print(f"② 相机→基座 → {round_pose(t)}")

    t2 = tf.lookup("base_link", "camera_link")
    ok.append(t2 is not None and abs(t2[0] + 0.32) < 1e-9)
    print(f"③ 反向 → {round_pose(t2)}")

    p = tf.transform_point("camera_link", "base_link", (0.0, 0.0, 0.0))
    ok.append(p is not None and abs(p[0] - 0.32) < 1e-9 and abs(p[2] - 0.35) < 1e-9)
    print(f"④ 相机原点 → 基座 {round_pose(p)}")

    # 链式：map→base 经过 odom
    tf.set("map", "odom", 1.0, 2.0, 0.0, 0.0)
    tf.set("odom", "base_link", 0.5, 0.0, 0.0, 0.0)
    t3 = tf.lookup("base_link", "map")
    ok.append(t3 is not None and abs(t3[0] - 1.5) < 1e-9 and abs(t3[1] - 2.0) < 1e-9)
    print(f"⑤ 链式 map→base → {round_pose(t3)}")

    # 旋转：基座朝左（90°），相机在前方 0.32 → map 上应是 (0, 0.32)
    tf.set("map", "odom", 0.0, 0.0, 0.0, 0.0)
    tf.set("odom", "base_link", 0.0, 0.0, 0.0, math.pi / 2)
    p2 = tf.transform_point("base_link", "map", (0.32, 0.0, 0.0))
    ok.append(p2 is not None and abs(p2[0]) < 1e-9 and abs(p2[1] - 0.32) < 1e-9)
    print(f"⑥ 旋转 90° → {round_pose(p2)}")

    # 不连通
    tf2 = TfTree({("a", "b"): (0, 0, 0, 0)})
    ok.append(tf2.lookup("a", "c") is None)
    print("⑦ 不连通 → None")

    # 高度可叠加
    ok.append(abs(tf.lookup("camera_link", "base_link")[2] - 0.35) < 1e-9)
    print("⑧ 高度 → 0.35")

    # 默认树包含必要坐标系
    ok.append({"map", "odom", "base_link", "camera_link", "laser_link"}
              <= set(TfTree().frames()))
    print(f"⑨ 坐标系 → {tf.frames()}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
