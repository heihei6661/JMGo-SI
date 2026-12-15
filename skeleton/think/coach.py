# -*- coding: utf-8 -*-
"""
coach.py —— 教练旁路：把「掌握度 / 六维追问 / HIC」接进对话主链路。

原则：不改 fallback 内核，只在 server 的出口包一层；任何异常都放行原答案。

三个触发点：
  ① 缺口（兜底判定=缺口 或 正文明确说没证据）→ 原答案末尾追加一个澄清问句，并挂起等回答；
  ② 复问（同一会话最近 10 轮内重复）→ 不再重复原答，改用掌握度探针（复问优先于缺口）；
  ③ 回答追问 → 把补充拼回原问题重答一次；追问结束按维度回写掌握度。

HIC：复问自动记一笔（hic.record("repeat")），其余类型由反馈账天然计入。
会话隔离：按 session 分桶；进程内状态，重启即清。
"""
import os
import re
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _p in (os.path.join(_ROOT, "logic"), _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mastery
import socratic
import hic
import feedback_store

_PENDING = {}      # session -> {q, st, concept, ts}
_RECENT = {}       # session -> [归一问题]
WINDOW = 10        # 复问判据：最近 10 轮内出现过
TTL = 600          # 追问挂起 10 分钟

_GREET = re.compile(r"^(你好|您好|在吗|谢谢|多谢|好的|好|嗯|哦|哈|再见|拜拜|ok|hi|hello)"
                    r"[。！!~～\s]*$", re.I)
_NEWQ = re.compile(r"([?？]\s*$|吗[。！!]?\s*$|呢[。！!]?\s*$|什么|怎么|为什么|如何|"
                   r"哪个|哪里|多少|谁|何时|是不是|能否|可以吗)")
_VERDICT = re.compile(r"【兜底判定】\s*([^\s（(]+)")
# 兜底判定常写作「推演」，但正文明确说了没证据——按缺口处理
_GAP_TEXT = re.compile(r"无法得出可靠结论|学科库未覆盖|不在账上|读不出|"
                       r"没取到|没有取到|证据不足|缺.{0,6}(槽位|口径|数据|信息)")

_LAYER = {"澄清": "表层", "假设": "语义", "证据": "语义",
          "视角": "语义", "后果": "直觉", "反思": "语义"}
_GAP_BY_DEPTH = {0: "defer", 1: "evidence", 2: "apply"}


def _norm(s):
    try:
        return feedback_store.normalize(s)
    except Exception:
        return (s or "").strip().lower()


def _is_greeting(t):
    return len(t) < 3 or bool(_GREET.match(t or ""))


def _looks_new_question(t):
    return len(t or "") > 8 and bool(_NEWQ.search(t or ""))


def concept_of(intent, text):
    """概念取意图实体 → 承接主体 → 句法主体 → 问题前 12 字（不猜语义）。"""
    try:
        ents = (intent or {}).get("entities") or []
        if ents:
            return str(ents[0])
        if (intent or {}).get("subject_hint"):
            return str(intent["subject_hint"])
    except Exception:
        pass
    try:
        import structure as ST
        sub = ST.extract(text or "").get("subject")
        if sub:
            return str(sub)
    except Exception:
        pass
    return (text or "这件事")[:12]


def note_question(session, text):
    """复问判据：同一会话最近 WINDOW 轮内出现同一归一问题。命中即记 HIC。"""
    key = _norm(text)
    if not key:
        return False
    hist = _RECENT.setdefault(session or "default", [])
    repeat = key in hist[-WINDOW:]
    if repeat:
        try:
            hic.record("repeat", text)
        except Exception:
            pass
    hist.append(key)
    del hist[:-50]
    return repeat


def _record_mastery(concept, dim, sat):
    layer = _LAYER.get(dim)
    if not layer:
        return
    try:
        mastery.record(concept, layer, bool(sat))
    except Exception:
        pass


def before(session, text):
    """消息进来先看：是不是在回答上一轮的追问。
    返回 None（正常走）/ ("ask", 问) / ("merge", 合并问句) / ("explain", 原问题)。"""
    p = _PENDING.get(session)
    if not p:
        return None
    if time.time() - p["ts"] > TTL:
        _PENDING.pop(session, None)
        return None
    t = (text or "").strip()
    if _is_greeting(t) or _looks_new_question(t):
        _PENDING.pop(session, None)          # 换话题：放弃追问，不硬接
        return None
    r = socratic.answer(p["st"], t)
    audit = ""
    if r.get("dim_done"):
        _record_mastery(p["concept"], r["dim_done"], r.get("sat"))
        layer = _LAYER.get(r["dim_done"], "?")
        audit += (f"\n【教练审查】维度完成 {r['dim_done']}→{layer}"
                  f"（{'过' if r.get('sat') else '未过'}，已回写掌握度）")
    if not r.get("done"):
        p["ts"] = time.time()
        audit += f"\n【教练审查】追问继续 · 维度={r['dim']} · 轮次={r['round']}/3"
        return ("ask", r, audit)
    _PENDING.pop(session, None)
    if "直接解释" in (r.get("reason") or ""):
        return ("explain", p["q"], audit + "\n【教练审查】用户选择直接解释 · 跳过追问 · 不二次追问")
    return ("merge", (p["q"] + " " + t).strip(),
            audit + f"\n【教练审查】追问结束 · 已探索={'、'.join(r.get('explored') or [])}"
                    f" · 按补充重答（不再二次追问）")


def _gap_type(reason, line):
    # 只看答案正文，不看 reason 里的「兜底判定=缺口」——否则永远命中「缺」字
    blob = line or ""
    if re.search(r"口径|对比", blob):
        return "multi"
    if re.search(r"证据|检索|未覆盖|未入账|不在账|无法得出可靠结论", blob):
        return "evidence"
    if re.search(r"缺|没取到|读不出|哪个", blob):
        return "defer"
    return "unknown"


def after(session, text, line, reason, intent, repeat=False, suppress=False):
    """答案出口：复问→探针（优先）；缺口→追问。返回 (line, reason)。"""
    if suppress:
        return line, reason
    if session in _PENDING:
        return line, reason

    verdict = ""
    m = _VERDICT.search(reason or "")
    if m:
        verdict = m.group(1)

    # ① 复问优先：重复同一问题说明上次没讲明白，先探针，不重复原答
    #    但闲聊/短句不探针——「你在干嘛呀」问两遍不该被当成没听懂
    _t = str(text or "").strip()
    # 短句默认不探针（「你在干嘛呀」问两遍不是没听懂）；
    # 但短的知识问句要探针——「什么是过拟合」只有 6 个字，仍然是知识问题。
    _know = re.search(r"什么是|是什么|为什么|如何|区别|原理|定义|怎么理解", _t)
    if repeat and (len(_t) > 12 or _know):
        pass
    elif repeat:
        return line, reason
    if repeat:
        c = concept_of(intent, text)
        a = mastery.assess(c)
        if a["depth"] < 3:
            st = socratic.start({"type": _GAP_BY_DEPTH[a["depth"]], "concept": c})
            q = socratic.ask(st)
            _PENDING[session] = {"q": text, "st": st, "concept": c, "ts": time.time()}
            lead = "（这个问题你问过一次了——先不重复，我换个问法确认一下。）\n\n"
            line = lead + socratic.render(q)
            reason = (reason or "") + (f"\n【教练追问】复问→改探针（{q['dim']}，"
                                       f"掌握深度 {a['depth']}：{a['level']}）"
                                       f"\n【教练审查】触发=复问 · 概念={c} · 掌握深度={a['depth']}"
                                       f"（{a['level']}）· 维度={q['dim']} · HIC=repeat+1"
                                       f"\n【答案替换】原答案本轮省略（回「直接解释」可取回）")
            return line, reason

    # ② 缺口：只有「用户没说清/歧义」才追问；检索缺候选是系统侧缺口，问用户没用
    if "缺候选" in (reason or ""):
        return line, reason
    # ②b 解释类问题不追问：问「为什么/原理/机制/是什么」要的是解释，
    # 把问题反问回去等于不答。只有用户明确要练习（考我/练习/教练）才走苏格拉底。
    _explain = re.search(r"为什么|为啥|怎么会|原理|机制|成因|怎么形成|"
                         r"是什么|什么是|区别|怎么工作", str(text or ""))
    _drill = re.search(r"考我|练习|教练|测试我|让我想|教教我", str(text or ""))
    if _explain and not _drill:
        return line, reason
    if verdict == "缺口" or _GAP_TEXT.search(line or ""):
        c = concept_of(intent, text)
        st = socratic.start({"type": _gap_type(reason, line), "concept": c})
        q = socratic.ask(st)
        _PENDING[session] = {"q": text, "st": st, "concept": c, "ts": time.time()}
        line = (line or "").rstrip() + "\n\n" + socratic.render(q)
        reason = (reason or "") + (f"\n【教练追问】缺口→先问再答（{q['dim']}，第 {q['round']}/3 轮）"
                                   f"\n【教练审查】触发=缺口 · 维度={q['dim']} · 轮次={q['round']}/3"
                                   f" · 概念={c} · 挂起=1")
        return line, reason

    return line, reason


def pending_of(session):
    p = _PENDING.get(session)
    return {"concept": p["concept"], "dim": p["st"]["order"][p["st"]["i"]]} if p else None


def clear(session=None):
    if session is None:
        _PENDING.clear()
        _RECENT.clear()
    else:
        _PENDING.pop(session, None)
        _RECENT.pop(session, None)
