"""
emotion_axioms.py —— 沙盘自我情绪回归（自我情绪公理 1-6 + 硬隔离 + 接线）

判据考前冻结：
  1 初始化：中性基准四元组；
  2 正/负触发 + 必执行衰减（0.92 / 0.88）；
  3 边界锁定 + 负向自检（≤-0.9 强制抬回保守线）；
  4 连续平静 6 轮强制归零；
  5 硬隔离：effects() 只含后置动作，无分支/迭代/检索/校验开关；
    server 里情绪评估在主干全部定稿之后（【兜底判定】之后）；
  6 分档只影响语气/质量标注，失败案例才入公理演化池；
  7 日志原文口径 + 渲染禁第一人称 / 禁替用户贴感受；
  8 失败案例入池：ok=False，只送案例不送情绪数值；
  9 新任务复位：上一轮情绪不跨任务；
 10 纯内存：不写公理库、无落盘接口；classify 入参只有沙盘自身信号。
"""
import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ROOT, "logic"), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import emotion as E
import render as R


def main():
    print("== 沙盘自我情绪：十题（判据考前冻结） ==")
    ok = []

    # ① 初始化
    e = E.Emotion()
    ok.append(e.valence == 0 and e.arousal == 0 and e.mood_hold_round == 0
              and e.trigger == E.TRIG_INIT)
    print(f"【第1题】初始化 → {e.log_line()}")

    # ② 正/负触发 + 衰减必执行
    p = E.Emotion().update(positive=True)
    n = E.Emotion().update(negative=True)
    ok.append(p.valence == Fraction(1, 5) * E.DECAY_V
              and p.arousal == Fraction(3, 20) * E.DECAY_A
              and p.trigger == E.TRIG_POS and p.mood_hold_round == 1
              and n.valence == Fraction(-1, 4) * E.DECAY_V
              and n.arousal == Fraction(1, 10) * E.DECAY_A
              and n.trigger == E.TRIG_NEG and n.mood_hold_round == 1)
    print(f"【第2题】触发+衰减 → 正 {p.valence}/{p.arousal}，"
          f"负 {n.valence}/{n.arousal}（每轮必衰减）")

    # ③ 边界 + 自检
    hi = E.Emotion()
    for _ in range(30):
        hi.update(positive=True)
    lo = E.Emotion()
    for _ in range(10):
        lo.update(negative=True)
    ok.append(hi.valence <= E.BOUND and hi.arousal <= E.BOUND
              and lo.valence >= -E.SELFCHECK and lo.selfcheck
              and lo.trigger == E.TRIG_SELFCHECK)
    print(f"【第3题】边界/自检 → 正向顶格 {float(hi.valence):.2f}，"
          f"负向自检 {float(lo.valence):.2f}（{lo.trigger}）")

    # ④ 六轮强制回归平静
    d = E.Emotion().update(positive=True)
    for _ in range(5):
        d.update()
    ok.append(d.valence == 0 and d.arousal == 0
              and d.trigger == E.TRIG_DECAY and d.mood_hold_round == E.HOLD_MAX)
    print(f"【第4题】衰减归零 → {d.log_line()}")

    # ⑤ 硬隔离：effects() 白名单 + server 顺序（主干定稿后才评估）
    eff = E.Emotion().effects()
    forbidden = {"max_branches", "belief_iter_cap", "allow_conjecture",
                 "retrieval", "verify", "dispatch", "parse", "constraints"}
    src = open(os.path.join(ROOT, "server.py"), encoding="utf-8").read()
    _after = src.find("EMO.Emotion()") > src.find("【兜底判定】")
    _no_branch = "_emo_branches" not in src and "_emo_conservative" not in src
    _spawn_std = "PH.spawn(text, _opts, max_branches=3)" in src
    ok.append(set(eff) == {"scope", "execution_effect", "log",
                           "tone", "mood", "intensity", "quality", "feed_evolution"}
              and not (set(eff) & forbidden)
              and eff["execution_effect"] == "none"
              and _after and _no_branch and _spawn_std)
    print(f"【第5题】硬隔离 → 白名单 {sorted(eff)}；server 评估在定稿后={_after}，"
          f"无执行期开关={_no_branch}，分支固定3={_spawn_std}")

    # ⑥ 分档只影响语气/质量；失败才入池
    hi2 = E.Emotion()
    for _ in range(3):
        hi2.update(positive=True)
    mid2 = E.Emotion()
    lo2 = E.Emotion()
    for _ in range(2):
        lo2.update(negative=True)
    ok.append(hi2.tone() == "积极" and hi2.quality() == "良好"
              and mid2.tone() == "中性" and mid2.quality() == "一般"
              and lo2.tone() == "谨慎" and lo2.quality() == "较差"
              and lo2.effects()["feed_evolution"]
              and not hi2.effects()["feed_evolution"])
    print(f"【第6题】分档 → 积极/良好、中性/一般、谨慎/较差；"
          f"失败入池={lo2.effects()['feed_evolution']}")

    # ⑦ 日志口径 + 渲染清洗 + 作用域声明（禁用户情绪归因）
    log = lo2.log_line()
    say = R.tone_adjust("我感到难过，这个结论一定是错的。", lo2)
    say2 = R.tone_adjust("你看起来很难过，答案是对的。", lo2)
    sl = lo2.scope_line(["负③联网检索超时/无有效证据"])
    ok.append("情绪状态：" in log and "valence=" in log and "arousal=" in log
              and "trigger=" in log
              and "我感到" not in say and "一定" not in say
              and "可能" in say and "不确定性" in say
              and "你看起来" not in say2 and "难过" not in say2
              and "答案是对的" in say2
              and "非用户情绪" in sl and "执行期影响=none" in sl)
    print(f"【第7题】日志/渲染 → {log}")
    print(f"  渲染后：{say!r}")
    print(f"  用户情绪归因已隔离：{say2!r}")

    # ⑧ 失败案例入公理演化池（临时样本账，不碰真池）
    import axioms as AX
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("[]")
    old = AX.SAMPLES
    try:
        AX.SAMPLES = tmp
        fs = lo2.failure_sample(goal="query_task", subject="甲",
                                defects=["负③联网检索超时/无有效证据"])
        cnt = AX.learn(fs)
        stored = AX.load_samples()
        ok.append(cnt == 1 and stored[0]["ok"] is False
                  and "valence" not in stored[0] and "arousal" not in stored[0]
                  and stored[0]["defects"])
    finally:
        AX.SAMPLES = old
        try:
            os.remove(tmp)
        except OSError:
            pass
    print(f"【第8题】失败案例入池 → ok=False，只含案例/缺陷，无情绪数值")

    # ⑨ 新任务复位：旧情绪不跨任务，对话上下文另存
    old_e = E.Emotion().update(negative=True)
    fresh = E.Emotion()
    ok.append(old_e.valence < 0 and fresh.valence == 0 and fresh.arousal == 0
              and fresh.trigger == E.TRIG_INIT)
    print(f"【第9题】新任务复位 → 旧 {float(old_e.valence):.2f} → "
          f"新 {float(fresh.valence):.2f}（{fresh.trigger}）")

    # ⑩ 纯内存 + 入参只有自身信号
    _ax = os.path.join(ROOT, "logic", "axioms.json")
    _b = os.path.getmtime(_ax) if os.path.exists(_ax) else None
    scratch = E.Emotion()
    for _ in range(3):
        scratch.update(negative=True)
    _a = os.path.getmtime(_ax) if os.path.exists(_ax) else None
    import inspect
    _params = set(inspect.signature(E.classify).parameters)
    _sys_only = _params == {"subject", "action", "constraints", "ontology",
                            "belief", "conflicts", "web_ok", "web_failed",
                            "gaps", "rounds"}
    ok.append(_b == _a and not hasattr(scratch, "save")
              and not hasattr(scratch, "dump") and _sys_only)
    print(f"【第10题】隔离 → 公理库 mtime 未变={_b == _a}，无落盘接口；"
          f"入参只含自身信号={_sys_only}")

    npass = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{npass}/{len(ok)} ==")
    print(f"PASS {npass}/{len(ok)}" if npass == len(ok) else "FAIL")


if __name__ == "__main__":
    main()
