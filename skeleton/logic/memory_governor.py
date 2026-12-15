"""
memory_governor.py —— 全局内存治理器（元公理：全局存储与演化）。

边界（元公理锁定，模块不可改写）：
  全局总内存硬上限 300MB；内核+存量基础数据固定 30MB；独立备用预留池 80MB
  （常规推理不占用，仅模块峰值临时扩容/故障快照/新模块）；剩余 190MB 分配给
  全部动态模块——各模块独立配额，模块之间默认不互相抢占。

通用淘汰纪律（所有演化模块共用，元公理③④⑤）：
  ① 占用达 90% 预警线 → 自动启动清理；
  ② 淘汰优先级：长期未使用 + 置信度偏低先清；高频调用、高置信度优先保留；
  ③ 淘汰条目移出主内存 → 可选冷归档（冷归档不计入 300MB，不参与实时推理）；
     再遇同类任务优先从冷归档恢复；无归档则依元公理重新演化；
  ④ 置信度动态更新：验证正确小幅上升，反例大幅衰减；低于阈值标记待淘汰；
  ⑤ 新增演化条目入库前必须过信念传播全局一致性校验，冲突严重直接拒绝。

磁盘文件即账本（纯符号系统：持久化字节 = 内存占用的账面口径）。
"""
import json
import os
import time
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
_L = os.path.join

# ---------------- 元公理边界（锁定） ----------------
GLOBAL_CAP = 300 * 1024 * 1024      # 全局总内存硬上限
BASE_FIXED = 30 * 1024 * 1024       # 内核+存量基础数据（固定占用）
RESERVE_POOL = 80 * 1024 * 1024     # 独立备用预留池（常规推理不占用）
DYNAMIC_CAP = GLOBAL_CAP - BASE_FIXED - RESERVE_POOL   # 190MB 动态配额
WARN_PCT = Fraction(9, 10)          # 90% 预警线
RESERVE_USED = [0]                  # 预留池当前借出量（峰值临时扩容记账）

# ---------------- 模块配额清单（元公理锁定） ----------------
MODULES = {
    "业务公理":             {"cap": 2 * 1024 * 1024,  "file": _L(_HERE, "axioms.json")},
    "公理演化样本池":       {"cap": 5 * 1024 * 1024,  "file": _L(_HERE, "axioms_samples.json")},
    "概念二阶签名/软相似库": {"cap": 5 * 1024 * 1024,  "file": _L(_HERE, "emerge", "soft_sim_state.json")},
    "信念传播临时证据缓存":  {"cap": 5 * 1024 * 1024,  "file": _L(_HERE, "belief_cache.json")},
    "实体共现&角色特征图":   {"cap": 5 * 1024 * 1024,  "file": _L(_HERE, "entity_cooccur.json")},
    "会话记忆池":           {"cap": 24 * 1024 * 1024, "file": _L(_HERE, "mind_index.json")},
    "常识种子库":           {"cap": 100 * 1024 * 1024, "file": _L(_HERE, "commonsense_book.json")},
    "多语言本体词库":       {"cap": 36 * 1024 * 1024,  "file": _L(_HERE, "ud_grammar.json")},
    "临时证据缓冲区":       {"cap": 8 * 1024 * 1024,   "file": _L(_HERE, "evidence_buffer.json")},
}

GOVERN_BOOK = _L(_HERE, "govern_book.json")   # 治理台账（淘汰/借还记录）


def usage(module):
    """模块内存占用（账面口径：持久化字节）。未知模块 → None。"""
    m = MODULES.get(module)
    if not m:
        return None
    f = m["file"]
    return os.path.getsize(f) if os.path.exists(f) else 0


def cap_of(module):
    m = MODULES.get(module)
    return m["cap"] if m else None


def check(module):
    """单模块体检：占用/配额/占比/预警。"""
    u, c = usage(module), cap_of(module)
    if u is None:
        return {"module": module, "error": "未知模块"}
    pct = Fraction(u, c) if c else Fraction(0)
    return {"module": module, "usage": u, "cap": c,
            "pct": f"{float(pct):.1%}",
            "warn": pct >= WARN_PCT,
            "over": u > c}


def audit():
    """全局总账：九模块 + 动态小计 + 全局边界核算。"""
    rows, dyn = [], 0
    for name in MODULES:
        u, c = usage(name), cap_of(name)
        dyn += u
        pct = Fraction(u, c) if c else Fraction(0)
        rows.append({"module": name, "usage": u, "cap": c,
                     "pct": f"{float(pct):.1%}", "warn": pct >= WARN_PCT,
                     "over": u > c})
    global_used = BASE_FIXED + RESERVE_USED[0] + dyn
    return {"modules": rows, "dynamic_used": dyn, "dynamic_cap": DYNAMIC_CAP,
            "global_used": global_used, "global_cap": GLOBAL_CAP,
            "reserve_used": RESERVE_USED[0], "reserve_pool": RESERVE_POOL,
            "global_ok": global_used <= GLOBAL_CAP}


def warn_modules():
    """达 90% 预警线的模块清单（清理流程入口）。"""
    return [r["module"] for r in audit()["modules"] if r["warn"] or r["over"]]


# ---------------- 预留池：峰值临时借用 / 用毕归还（元公理·边界） ----------------
def reserve_take(module, nbytes):
    """模块峰值临时扩容：从预留池借（不超过预留池余量）。"""
    free = RESERVE_POOL - RESERVE_USED[0]
    got = min(nbytes, free)
    RESERVE_USED[0] += got
    _book({"t": "reserve_take", "module": module, "bytes": got, "ts": int(time.time())})
    return got


def reserve_return(module, nbytes):
    """推理完成 → 归还借用的预留池空间。"""
    RESERVE_USED[0] = max(0, RESERVE_USED[0] - nbytes)
    _book({"t": "reserve_return", "module": module, "bytes": nbytes, "ts": int(time.time())})
    return RESERVE_USED[0]


# ---------------- 治理台账 ----------------
def _book(rec):
    try:
        book = []
        if os.path.exists(GOVERN_BOOK):
            with open(GOVERN_BOOK, encoding="utf-8") as fh:
                book = json.load(fh)
        book.append(rec)
        if len(book) > 300:
            book = book[-300:]
        with open(GOVERN_BOOK, "w", encoding="utf-8") as fh:
            json.dump(book, fh, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        pass


# ---------------- 考卷（边界与配额逐条冻结判据） ----------------
def demonstrate():
    print("== 全局内存治理器（边界/配额/预警/预留池：五题，判据考前冻结） ==")
    ok = []
    # ① 边界核算：30 固定 + 80 预留 + 190 动态 = 300
    ok.append(BASE_FIXED + RESERVE_POOL + DYNAMIC_CAP == GLOBAL_CAP)
    print(f"【第1题】边界核算：30MB 固定 + 80MB 预留 + {DYNAMIC_CAP // 1048576}MB 动态 "
          f"= {GLOBAL_CAP // 1048576}MB（总硬上限）")
    # ② 配额清单：九模块齐且总和 = 190MB
    total_cap = sum(m["cap"] for m in MODULES.values())
    ok.append(len(MODULES) == 9 and total_cap == DYNAMIC_CAP)
    print(f"【第2题】配额清单：{len(MODULES)} 模块，配额合计 {total_cap // 1048576}MB"
          f" = 动态配额（不互相抢占）")
    # ③ 单模块体检：业务公理实际占用 + 预警态判定
    r = check("业务公理")
    ok.append(r["usage"] > 0 and r["cap"] == 2 * 1024 * 1024 and not r["over"])
    print(f"【第3题】单模块体检：业务公理 {r['usage']}B / {r['cap'] // 1048576}MB "
          f"({r['pct']}) 预警={r['warn']}")
    # ④ 预留池借还：峰值借 → 归还后清零；超借截断
    got = reserve_take("测试模块", 60 * 1024 * 1024)
    got2 = reserve_take("测试模块", 60 * 1024 * 1024)     # 再借 60 → 只剩 20 可借
    ret = reserve_return("测试模块", got + got2)
    ok.append(got == 60 * 1024 * 1024 and got2 == 20 * 1024 * 1024
              and RESERVE_USED[0] == 0)
    print(f"【第4题】预留池：借 {got // 1048576}MB + {got2 // 1048576}MB（超借截断）"
          f"，归还后余量归零（常规推理不占预留池）")
    # ⑤ 全局总账：当前全部模块占用 + 固定 ≤ 300MB
    a = audit()
    ok.append(a["global_ok"] and len(a["modules"]) == 9)
    print(f"【第5题】全局总账：已用 {a['global_used'] // 1048576}MB / 300MB，"
          f"九模块在册，边界内={a['global_ok']}")
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
