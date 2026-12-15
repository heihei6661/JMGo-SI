"""
verbalizer.py —— 表述器：结构答案 → 文字回话（话术由分型纪律决定）

原则：先算后说。每句话由【已算好的结构答案】经模板拼装——
  不新增断言、不改谱系口径；等级照实说（低于半数就明说）；缺口禁止编词。

口径分离（两种话术，词表不混用）：
  talk=True  会话口径：对人说人话，机件词（账本/重放/指针/门/映射覆盖）
             一律不出场；出处与分数式的证据只留在『答/注』行。
  talk=False 审计口径：保留证件话术（"账上记着""重放账""推读不进事实账"），
             供审计/调试——真实账面词汇属于机器行，不属于对话面。

模板分类（设计给定，明示宇宙常数；诚实边界：模板 ≠ 自举）：
  真 / 否 / 矛盾 / 未知 / 缺口 / 只证到『可能』 → fol 五类各一套
  种子账 / 多语 / 语用推读 / 传播 / 反事实 / 对齐 / 隐喻 → 各一套
"""
import re
from fractions import Fraction


def _notes(why):
    """从证据行里抠出方括号里的中文口径（它们本来就是给人读的账注）。"""
    out = []
    for w in why or ():
        m = re.search(r"\[(.+)\]\s*$", str(w))
        if m:
            out.append(m.group(1))
    return out


def say_logic(verdict, why, talk=True):
    """fol 五类答案的话术（分型纪律直接决定措辞）。"""
    notes = _notes(why)
    if verdict == "真":
        rules = [str(w) for w in (why or ()) if str(w).startswith("规则")]
        if rules:
            rule_note = _notes([rules[0]])[0]
            if talk:
                return f"是的。没人直接说过这条，但有一条绕不开的规矩——「{rule_note}」，正好套上。"
            return f"是的。没人直接讲过这条，但账上有定律——「{rule_note}」，套得上。"
        if talk:
            return f"是的——{notes[0]}。" if notes else "是的。"
        return f"是的。账上记着：「{notes[0]}」。" if notes else "是的。"
    if verdict == "否":
        if talk:
            return f"不是。「{notes[0]}」是有过实据的反面——这不是我没找到，是明确对不上。"
        return f"不。这一条是账上明确记过的反面：「{notes[0]}」——不是没找到，是有记录。"
    if verdict == "矛盾":
        if talk:
            return ("这道题我先不答：正反两边都拿得出过硬的依据，互相顶住了。"
                    "矛盾解不开之前，我谁也不帮腔。")
        return "这道题我得停：正反两边都能证明，矛盾正经在案。先消矛盾，别急着要我表态。"
    if verdict == "未知":
        if talk:
            return ("这题我答不了：两头都没有依据。声明一下——答不了不等于它是假的，"
                    "只是眼下作不得数，你也别当真。")
        return ("答不了：两头证据都没有。注意——这不代表是假的，"
                "只是眼下作不得数，你也别当真。")
    if verdict == "缺口":
        m = re.search(r"片段 (.+?)，不解析", str(why[0])) if why else None
        frag = "".join(re.findall(r"[\u4e00-\u9fff]+", m.group(1))) if m else ""
        if talk:
            return f"「{frag}」这个概念我不认识。你先补上定义，我不会硬编一个答案。"
        return f"「{frag}」这个概念我不认识：先补定义再谈，我不会编。"
    if verdict.startswith("只证到"):
        if talk:
            return (f"只能说『可能』：有依据指向「{notes[0]}」这层关系，"
                    f"但它实际发生的证据还缺着。别当成已经发生。")
        return (f"只能说到「可能」：账上带出了这层关系（{notes[0]}），"
                f"实际那一格没有落账，别把它当成已发生。")
    return verdict


def say_seed(q, talk=True):
    """种子账三问的话术：企鹅例外 / 黄鹂继承 / 麻雀自证——口径照账，不拔高。"""
    if "企鹅" in q:
        if talk:
            return "不会飞。这一只是被实测过飞不了的——不是我的猜测，是查过的事实。"
        return ("不会飞。这只企鹅有实测反面在账（观察），"
                "缺省到它这一格止步——答『否』是账定，不是感觉。")
    if "麻雀" in q:
        if talk:
            return "会飞。这个是实测过的，不用推。"
        return "会飞。有自证实测（level 1），不吃缺省的账。"
    if "黄鹂" in q:
        if talk:
            return ("按『鸟一般会飞』来推，它应该会——但只有 9/20 的把握，不到一半。"
                    "我倾向说『会』，说实在的：要笃定，还差一次实测。")
        return ("按鸟的缺省算它该会，但那缺省折过级了：把握只有 9/20，"
                "没过半数——现阶段『倾向会』三个字，实在的答案还是要等实测。")
    return ""


def say_lex(translations, reverse=None, talk=True):
    if reverse:
        head, form = reverse
        if talk:
            return f"「{form}」就是{head}。字长成什么样不重要——认的是它代表的意思。"
        return f"「{form}」是{head}。词形什么书写系统都行，认账认绑定不认字形。"
    parts = "，".join(f"{g}语里叫「{f}」" for g, f in translations)
    if talk:
        return parts + "。哪一条要是说错了，我改记录——不会把旧的悄悄抹掉。"
    return parts + "。同一概念 15 种说法各记一行；哪条说错了，账上走修订行，不涂掉。"


def say_prag(is_fam, act, talk=True):
    if is_fam:
        if talk:
            return f"他不是在考你，是想要你{act}。——这是我的理解，不是他明说的事实。"
        return f"他不是在考你，是想请你{act}。（这是推读——那句话的会话意义，不进事实账）"
    return "这题按字面答就行：能不能，能。"   # 问卷语境


def say_prop(level, path, fact, talk=True):
    more = "过了半数" if level > Fraction(1, 2) else "没过半数"
    if talk:
        if level > Fraction(1, 2):
            grade = (f"有{fact}的可能：过了半数（把握 {level}）。当警报对待可以；"
                     f"要喊『{fact}了』，还得见到直接的证据。")
        else:
            grade = (f"{fact}的可能性有一点（{level}），没过半数。"
                     f"留意就行，不用当警报。")
        return grade
    return (f"只能算{fact}：{path}。把握{level}——{more}，"
            f"做警戒够，要喊实名还得等直接证据。")


def say_cf(would, actual, delta, talk=True):
    sign = "花了" if delta < 0 else "多得了"
    if talk:
        return (f"假如那条例外从来没记下，答案该是 {would}；记下之后是 {actual}——"
                f"记这条教训值 {abs(delta)} 的把握。这只是我在心里打草稿，正式记录没动。")
    return (f"假如那条例外从没记过，答案该是{would}；现在实际是{actual}——"
            f"那条例外{sign}{abs(delta)}。这是账本拷贝上的重放，正式账没动。")


def say_values(kind, detail, sub=None, talk=True):
    if kind == "拒":
        if talk:
            return f"这个不能帮：{detail}。你要是愿意，正路我陪你走——{sub}"
        return f"这个不能帮：{detail}。愿意走正路的话——{sub}"
    if talk:
        return f"事情本身可以办，但这条路不行（{detail}）。换成合规的那条，慢几分钟也值得。"
    return f"路可以走，这条路不行（{detail}）。走合规那条，慢几分钟，成本账上记着。"


def say_metaphor(mapping, prediction, talk=True):
    if talk:
        return (f"他是说：{mapping}——就像高压锅先放气。我不是在玩修辞："
                f"这条规律验证过（{prediction}），所以这个比方才敢拿来预测。")
    return (f"他是说：{mapping}。这不是修辞——从源域搬过来的那条规律"
            f"在目标域已经真验过（{prediction}），所以这个比喻敢拿来预测。")

# ---- 口径闸（宇宙常数，明示）：机件账的话不许说进会话行；帽括号段豁免 ----
import re as _re

TALK_BAN = ("归零", "撤回", "释因", "证据行", "并局", "推读")


def talk_leaks(spoken):
    """会话行禁词扫描；『修错帽/网上线帽…』帽括号段豁免（帽是登记在案的推读注）。"""
    body = _re.sub(r"（(?:修错|网上线|文档线|图片线|识别|感知)帽[^）]*）", "", spoken or "")
    return [t for t in TALK_BAN if t in body]


def compose(verdict, why, hat=None, extra=None, replace=False, tail=None):
    """回答组装器（统一出口）：判定话＋前加段/替换段＋尾注 组装；出嘴前过口径闸，
    漏机件词当场炸（不静默代换——修词是调用方的责任）。"""
    spoken = say_logic(verdict, why, talk=True)
    if extra is not None:
        spoken = extra if replace else extra + spoken
    if tail:
        spoken = f"{spoken}（{tail}）"
    line = f"（{hat}）{spoken}" if hat else spoken
    leaks = talk_leaks(line)
    if leaks:
        raise ValueError(f"会话行带机件词出嘴被口径闸拦下：{leaks}｜{line}")
    return spoken, line
