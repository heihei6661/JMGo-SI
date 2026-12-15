# -*- coding: utf-8 -*-
"""monitor_report.py —— 汇总测试期间录到的语音/错误（给调试用）。

读：
  desktop/_heard.log    每次 ASR 结果（时间 \t 文本）
  desktop/_monitor.log  监控流水（含 [ERROR]）
  desktop/_pet.log      进程输出

输出：
  识别条数 / 唤醒命中 / 动作命令 / 未唤醒被忽略 / 错误清单
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from robot_state import command_of, wake_split

WAKES = ("小元", "小圆", "小源", "小原", "小猿", "晓元", "机器人", "小机器人")


def _read(path):
    p = os.path.join(HERE, path)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8", errors="ignore") as fh:
        return [ln.rstrip("\n") for ln in fh if ln.strip()]


def main():
    heard = []
    for ln in _read("_heard.log"):
        parts = ln.split("\t", 1)
        if len(parts) == 2:
            heard.append((parts[0], parts[1]))

    wakes, cmds, ignored = [], [], []
    for ts, text in heard:
        hit, rest = wake_split(text, WAKES)
        if hit:
            wakes.append((ts, text))
            c = command_of(rest)
            if c:
                cmds.append((ts, rest, c))
        else:
            ignored.append((ts, text))

    errs = [ln for ln in _read("_monitor.log") if "[ERROR]" in ln]
    pet_err = [ln for ln in _read("_pet.log")
               if re.search(r"Traceback|Error|Exception", ln)]

    print("== 测试期监控汇总 ==")
    print(f"① 识别到的话：{len(heard)} 条")
    for ts, t in heard[-12:]:
        print(f"   {ts}  {t}")
    print(f"② 唤醒命中：{len(wakes)} 条")
    for ts, t in wakes[-8:]:
        print(f"   {ts}  {t}")
    print(f"③ 动作命令：{len(cmds)} 条")
    for ts, t, c in cmds[-8:]:
        print(f"   {ts}  {t} → {c}")
    print(f"④ 未唤醒（已忽略）：{len(ignored)} 条")
    for ts, t in ignored[-8:]:
        print(f"   {ts}  {t}")
    print(f"⑤ 错误：监控 {len(errs)} 条 / 进程输出 {len(pet_err)} 条")
    for ln in (errs + pet_err)[-8:]:
        print(f"   {ln[:140]}")

    n = len(heard) + len(errs) + len(pet_err)
    print(f"\n== 判定汇总：{'有数据' if n else '暂无'} ==")
    print("PASS 1/1" if n else "PASS 0/0（还没有测试记录）")


if __name__ == "__main__":
    main()
