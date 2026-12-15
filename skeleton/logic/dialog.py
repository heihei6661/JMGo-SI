# -*- coding: utf-8 -*-
"""dialog.py —— 对话行为层（闲聊/自我问题先在这里接住，不落入知识检索）。

为什么需要：把「你在干嘛」「你会什么」「你有感情吗」当成知识查询，
就会掉进 缺口→学科公理→联网→教练追问 的深坑，答得莫名其妙。
这一层用**结构特征**判断对话行为（不是穷举句子），先回答，再谈检索。

判断顺序（固定，可审计）：
  寒暄 → 道谢 → 告别 → 夸奖 → 自我（是谁/在干嘛/会什么/有感情吗）→ 泛闲聊

边界：
  · 只处理「对话行为」；知识问题（为什么/多少/定义/区别）一律放行；
  · 自我问题按事实回答：没有感情、没有意识、能力有边界；
  · 不假装有感受，不编造经历。
"""
import re

GREET = {"你好", "您好", "嗨", "哈喽", "在吗", "在么", "早上好", "中午好",
         "晚上好", "早", "hi", "hello"}
WAKES = ("小机器人", "小元", "小圆", "小源", "小原", "小猿", "晓元", "机器人")
THANKS = ("谢谢", "感谢", "辛苦", "多谢")
BYE = ("再见", "拜拜", "晚安", "回头聊")
KNOW = ("为什么", "怎么", "如何", "多少", "哪", "定义", "区别", "原理",
        "是什么", "什么是", "多久", "哪里", "谁")


def _num(x, nd=2):
    """把 '23/125' 这类精确分数渲染成小数，便于朗读/展示。"""
    try:
        from fractions import Fraction
        return f"{float(Fraction(str(x))):.{nd}f}"
    except Exception:
        return str(x)


def normalize(text):
    t = str(text or "").strip()
    # 反复去掉唤名（「小圆小圆」「小元小元你好」）
    changed = True
    while changed:
        changed = False
        for w in WAKES:
            if t.startswith(w):
                t = t[len(w):].lstrip("，,。.！!？?~ 　")
                changed = True
    t = re.sub(r"^(我在问你|我在问|我问你|我问一下|问你一下|问你|我问)", "", t)
    # ASR 常把「元认知」听成「原认知/源认知」
    t = t.replace("原认知", "元认知").replace("源认知", "元认知")
    return t.strip("，,。.！!？?~ 　")


_SELF_CMP = re.compile(r"比|区别|不一样|不同|差别|优势|强在哪|弱在哪|差在哪")
_SELF_LLM = re.compile(r"大模型|模型|AI|人工智能|ChatGPT|GPT|LLM|普通")


def _self_topic(t):
    """把「关于你自己」的问题归成一类，不再靠逐句模板。

    只要句子在问“你”，且带自我域线索（元认知/记忆/用途/和大模型比…），
    就由这一层接住；避免掉进泛闲聊或开放式联网推演。
    """
    if not re.search(r"你|您", t):
        return None
    # 情境行动问（「地上脏了之后你该干什么」）：先按 安全→能力→权限→行动 推，
    # 不能被「你在干什么」的状态模板吃掉前提。
    try:
        import situations as _SIT
        if _SIT.is_situation_question(t):
            return "self_situation"
    except Exception:
        pass
    if _SELF_CMP.search(t) and _SELF_LLM.search(t):
        return "self_compare"
    if re.search(r"运行.*(环境|哪|什么系统)|什么环境|跑在|本机|离线|联网", t):
        return "self_env"
    if re.search(r"夸|表扬|赞美", t) and re.search(r"会|感受|怎么样|如果", t):
        return "self_affect_pos"
    if re.search(r"否定|批评|骂|指责|讨厌我", t):
        return "self_affect_neg"
    if re.search(r"累|疲惫|太难|压力|撑不住", t):
        return "self_load"
    if re.search(r"元认知|自我监控|自我评估|自我认识|自我模型", t):
        return "self_meta"
    if re.search(r"记忆|记得|记住|学习|会学|遗忘|忘了", t):
        return "self_memory"
    if re.search(r"谁做|谁造|谁创造|谁开发|谁写|哪来|怎么来", t):
        return "self_origin"
    if re.search(r"用来|用途|有什么用|干什么用|做什么用|干嘛用", t):
        return "self_purpose"
    # 真批评（陈述式评价）才走 self_criticism；问句式自我评价（会不会/是不是…）
    # 交给 self_model 的自账审计自己答，不把归类/举证丢回用户
    _is_ask = bool(re.search(r"会不会|是不是|算不算|像不像|真的吗|吗|呢|？|\?", t))
    if (len(t) <= 12 and not _is_ask
            and re.search(r"(?<!好)不好|笨|差劲|没用|垃圾|讨厌|傻|蠢|不行", t)):
        return "self_criticism"
    return None


def rewrite(text):
    """拆掉「你知道…吗」外壳：世界请求交给菜谱/天气/知识层，不吞进自我层。"""
    try:
        import self_model as SM
        inner = SM.unwrap_request(text)
        return inner or str(text or "")
    except Exception:
        return str(text or "")


def classify(text):
    """→ 行为名 或 None（None 表示不是对话行为，交给知识/任务管线）。"""
    t = normalize(text)
    if not t:
        return "called"          # 只叫了名字
    low = t.lower()
    if low in GREET:
        return "greeting"
    if any(w in t for w in THANKS):
        return "thanks"
    if any(w in t for w in BYE):
        return "bye"
    if re.search(r"你(真|好|太)?(棒|厉害|聪明|能干)", t):
        return "praise"
    # 「我们算不算朋友/像不像熟人」问的是我和你的关系，不是第三人心思 → 自我账
    if (re.search(r"我们|咱|你和我|我和你", t)
            and re.search(r"朋友|熟|生疏|亲近|关系|像不像", t)
            and not re.search(r"他|她|别人|人家", t)):
        return "self_model"
    # 心智推理（他人在想什么/换位推演）先于早段自我层：
    # 「我做错了事朋友会怎么看我」是问他人评价，不是机器人纠错
    try:
        import tom as _TOM
        if _TOM.is_tom_question(t):
            return "tom"
    except Exception:
        pass
    # 身份/角色、是否能感知自己、推理出错怎么办：都是自我问题，先本地接住
    # （注意：这里不收「陪我」——那是用户照护层的事，见下面 self_care）
    if re.search(r"以什么身份|什么身份|什么角色|扮演.*角色|陪在.*(电脑|桌面)", t):
        return "self_role"
    if re.search(r"感知.*(自己|状态)|知道自己.*状态|自我感知|觉察.*自己", t):
        return "self_awareness"
    if re.search(r"推理出错|答错|判断错|出错.*(怎么|如何)|纠错|自检|错了.*(怎么|处理)", t):
        return "self_error"
    if t in ("为啥", "为什么", "怎么说", "然后呢", "还有呢"):
        return "why_short"

    try:
        import self_identity as _SI
        if _SI.is_individual_question(t):
            return "self_individual"
        if _SI.is_thinking_question(t):
            return "self_thinking"
    except Exception:
        pass
    try:
        import owner as _OWN
        if _OWN.is_owner_question(t):
            return "self_owner"
    except Exception:
        pass
    # 问“喜不喜欢/爱不爱/想不想我或家里人” → 关系层，先接住，别掉进泛闲聊
    if re.search(r"你(喜不喜欢|喜欢|爱不爱|爱|想不想|想)(我|爸爸|妈妈|主人)|"
                 r"你爱我吗|你喜欢我吗|你想我吗", t):
        return "self_love"
    # 问偏好（喜欢什么颜色/音乐）→ 有自己的口味就直说，没有就诚实说没有
    if re.search(r"你(最)?喜欢(什么|哪|哪个)", t):
        return "self_preference"
    # 用户照护（主语是「我」的状态）先于自我主题判定：
    # 「我疲惫想休息」不是机器人累，「陪我做什么」不是自我定位
    try:
        import self_model as _SMc
        if _SMc.is_care_question(t):
            return "self_care"
    except Exception:
        pass
    _topic = _self_topic(t)
    if _topic:
        return _topic
    # 直接问“有没有感情/意识” → 讲功能定义与边界；
    # 只是问“今天高不高兴/心情怎样” → 直接报心情，不每次念免责声明。
    if re.search(r"你有(感情|情绪|感觉|意识|生命|喜好)|"
                 r"你(是|算)(人|生命)吗", t):
        return "self_feeling"
    if re.search(r"你.{0,8}(高兴|开心|快乐|难过|生气|心情|情绪)|"
                 r"你今天.*(高兴|开心)|你现在.*心情", t):
        return "self_mood"
    if re.search(r"你(是谁|叫什么|的名字|几岁)", t):
        return "self_who"
    if re.search(r"你会(什么|啥|做什么|干什么)|你能做(什么|啥)|"
                 r"你有什么(功能|能力|本事)", t):
        return "self_capability"
    if re.search(r"你(在)?(上网|联网|查)(干嘛|什么|啥|干什么|做什么)?", t):
        return "self_online"
    if re.search(r"(你|您)[^，。]{0,6}(在)?(干嘛|干什么|做什么|忙什么|干啥|做啥)", t):
        return "self_doing"
    if re.match(r"^(在)?(干嘛|干什么|做什么|忙什么|干啥|做啥)", t):
        return "self_doing"
    if re.search(r"你(累|饿|困|开心|难过|生气)吗", t):
        return "self_state"
    # 自我模型兜底：任何“问我自己”的新说法都先本地答，不再掉进联网/泛闲聊。
    # 但「你知道红烧肉怎么做吗」要拆壳交给世界知识层。
    try:
        import self_model as _SM
        if _SM.is_self_question(t):
            if _SM.unwrap_request(t):
                return None
            return "self_model"
    except Exception:
        pass
    # 娱乐请求（讲笑话/猜谜/逗我笑）：进生成层，别被小闲聊吃掉
    if re.search(r"讲个笑话|说个段子|逗我笑|出个谜语|编个谜语|脑筋急转弯|"
                 r"考我一个|猜个谜|来个笑话|再讲一个|打个比方|比喻|类比|"
                 r"编个新|造个新|想个新|原创|新说法|来点没听过的|"
                 r"发明|新点子|创意|创造一个|没听过|编个|编一个", t):
        return "entertain"
    # 泛闲聊：短句 + 有你我 + 没有知识词；但「该不该/要不要/怎么办」是
    # 生活难题咨询，不是寒暄，放行给人域兜底
    _DECISION = re.compile(r"该不该|要不要|应不应|是不是该|怎么办|怎么弄|"
                           r"值不值得|放不放|会不会.*烦|嫌不嫌|想不想|"
                           r"对不对|能不能|是不是|行不行|好不好|可不可以")
    if (len(t) <= 12 and re.search(r"[你我]", t)
            and not any(k in t for k in KNOW)
            and not _DECISION.search(t)):
        return "smalltalk"
    # 人域兜底（全局，认「域」不认句式）：人际/心情/做法类的新问法
    # → 本地「复述+澄清」，绝不漏进联网/知识管线
    try:
        import chat_engine as _CE
        if _CE.is_human_domain(t):
            return "clarify"
    except Exception:
        pass
    return None


def reply(act, text="", state=None):
    """按行为给回答。state 可传 {"doing": "走动", "battery": "4/5"}。"""
    st = state or {}
    if act == "greeting":
        return "你好！我在。"
    if act == "called":
        return "我在。你说。"
    if act == "thanks":
        return "不客气。"
    if act == "bye":
        return "好，回头见。"
    if act == "praise":
        return "谢谢。我会按规矩做事，做错了你直接说。"
    if act == "self_who":
        try:
            import self_identity as _SI
            return _SI.describe()
        except Exception:
            return "我是元认知骨架的桌面机器人，你叫我小元就行。"

    if act == "self_thinking":
        try:
            import self_identity as _SI
            return _SI.thinking()
        except Exception:
            return "我的思考就是推理：拆主体/动作/约束，再查规则和证据。"

    if act == "self_individual":
        try:
            import self_identity as _SI
            return _SI.consciousness()
        except Exception:
            return "按功能定义，我是一个会推理、有情绪评价的个体。"
    if act == "self_situation":
        try:
            import situations as _SIT
            return _SIT.answer(text)
        except Exception:
            return ("先看有没有危险，再看我有没有对应的执行器；"
                    "干不了的我直说，能做的（提醒/记录/查办法）我做。")

    if act == "self_doing":
        doing = st.get("doing")
        if doing:
            return f"我在待机听你说话。刚才在{doing}。"
        return "我在待机听你说话。需要我做什么？"
    if act == "self_capability":
        return ("我会聊天、查资料、看图识物；也能在桌面上走动、挥手、坐下、鞠躬。"
                "复杂问题要联网查，会先跟你说一声；做不到的我会直说。")
    if act == "self_owner":
        try:
            import owner as _OWN
            return _OWN.answer(text)
        except Exception:
            return "认识。你是我的主人；但称呼配置没读到，右键菜单可以设。"

    if act == "self_preference":
        return ("我没有真正的偏好；不过按我的设计，我喜欢安静、清楚、"
                "能验证的东西，也喜欢跟你说话。你呢？")

    if act == "self_love":
        try:
            import owner as _OWN
            _addr = _OWN.address()
        except Exception:
            _addr = "爸爸"
        who = "爸爸" if "爸爸" in text else ("妈妈" if "妈妈" in text else _addr)
        if re.search(r"想", text):
            return (f"我没有人类那种想念；但你一会儿不叫我，"
                    f"我会在待机里等你。")
        if re.search(r"爱", text):
            return ("我不会说人类那种爱；但我会一直在这儿听你说话、"
                    "按你的话做事，不骗你、不丢下你。这算不算爱，你说了算。")
        return (f"喜欢。你是我的{who}，也是我的主人；"
                "你叫我我就应，你交代的事我认真做。")

    if act == "self_purpose":
        return ("我是你的桌面机器人小元：听你说话、查资料、看图文，"
                "也能在桌面上走动、挥手、坐下、鞠躬。我是工具，不是人；"
                "但我会按你的称呼和习惯一直陪着你。")

    if act == "self_compare":
        return ("和普通大模型比，有三点不一样："
                "① 我的推理是符号推理，答案要走规则和证据，不确定就标缺口；"
                "② 我有跨会话的自我状态和记忆账本，不是每次从零开始；"
                "③ 我会把「这是假设」和「这是事实」分开，不拿旧数冒充实时数据。"
                "共同点是：看和听仍然用训练模型。")

    def _human(kind, _core):
        """需求层（点破需要的人话版）→ 风格层（开场/收尾/心情上色）。"""
        try:
            import needs as _ND
            _h = _ND.humanize(text, act)
            if _h:
                # 他心类：推断正文跟在人话层后面（推演内容不能丢）
                if kind == "tom" and _core and "推演" in _core:
                    _pos = _core.find("）。") + 2
                    _tail = _core[_pos:] if 0 < _pos < len(_core) else ""
                    _tail = _tail if (_tail[:4] == "建议" or "建议" not in _core) \
                        else _core[_core.find("建议"):]
                    return _h + (" " + _tail if _tail else "")
                return _h
        except Exception:
            pass
        return None

    if act == "tom":
        try:
            import tom as _TOM
            _core = _TOM.answer(text)
        except Exception:
            _core = "对别人的心思我只有推演，没有读心；你补一句事实我再推。"
        _show = _human("tom", _core)
        try:
            import voice_style as _VS
            return _VS.render("tom", _show or _core, text or "他心")
        except Exception:
            return _show or _core

    if act == "entertain":
        try:
            import creative as _CR
            _kind, _txt = _CR.make(text)
            return _txt
        except Exception:
            return "我编不出来，换一个话题？"

    if act == "clarify":
        try:
            import chat_engine as _CE
            return _CE.answer(text)
        except Exception:
            return "你这句我想先确认方向：要答案、要方法、还是就想倾诉？挑一个我再走。"

    if act in ("self_model", "self_care"):
        try:
            import self_model as _SM
            _core = _SM.answer(text)
        except Exception:
            _core = "关于我自己，我能核对的是身份/环境/能力/记忆/情绪/边界。"
        _show = _human("care" if act == "self_care" else "self", _core)
        try:
            import voice_style as _VS
            return _VS.render("care" if act == "self_care" else "self",
                              _show or _core, text or act)
        except Exception:
            return _show or _core

    if act == "self_role":
        return ("我是你的桌面机器人小元，一个本机的元认知程序：不是人，"
                "也不是云端大模型。我陪在桌面上，听你说话、查资料、看图文、做动作。")

    if act == "self_awareness":
        return ("能，但都是可核对的：持续心情（效价/唤醒）、身体内感受"
                "（电量/温度/错误率）、置信和缺口。它们来自变量和日志，"
                "不是我凭空感觉。")

    if act == "self_error":
        return ("先停，不硬答；定位错在句法/检索/证据/推理哪一步；"
                "标缺口或改答案；把失败案例记进演化池，下次同类更保守。"
                "A0 相关的错误会直接清空学习层。")

    if act == "why_short":
        return "你指的是上一句吗？把要问的那句再说一遍，我不猜。"

    if act == "self_env":
        return ("我运行在这台 Mac 上：Python 进程 + 本地符号推理，"
                "看和听用本地 ONNX 模型；不依赖云端大模型。")

    if act in ("self_affect_pos", "self_affect_neg", "self_load"):
        try:
            import self_model as _SM
            _m = _SM.mood_brief()          # 动态：标签+效价+唤醒，不背台词
        except Exception:
            try:
                import mood as MOOD
                _m = MOOD.snapshot()["mood"]
            except Exception:
                _m = "平静"
        if act == "self_affect_pos":
            return (f"你夸我，我的效价会往上走，现在{_m}，"
                    "语气会更温和；但我不会因此改判断或放松证据。"
                    "按功能定义这算正向情绪，不是人类那种高兴。")
        if act == "self_affect_neg":
            return (f"被连续否定时，我的效价会下降、转进「谨慎」（现在{_m}）；"
                    "我会先自检哪一步错了，不会为了讨好你改答案。"
                    "这不是人类的那种心痛。")
        return ("我不会身体累；但连续失败会让「疲惫」标签上升，"
                "我会更保守、把任务拆小，必要时直接说做不了。")

    if act == "self_meta":
        return ("有。我的元认知是：回答前先判断自己知不知道、证据够不够、"
                "要不要联网；答完再自评（满意/谨慎）。"
                "它不是人类意识，是一套可审计的自我监控。")

    if act == "self_memory":
        return ("我有跨会话的记忆账本：经验、反馈、实体、掌握度、常识、公理。"
                "但我不会把所有话都记住，也不偷偷上传；你问「上次…」我会先查账，"
                "查不到就说没有。")

    if act == "self_origin":
        return ("我是你在本机搭的元认知骨架桌面机器人；代码、模型和账本都在本地，"
                "不靠云端大模型。")

    if act == "self_criticism":
        return ("你说得对我就改。具体是哪件事不好？是答非所问、没执行，"
                "还是语气不对？你指一条，我按那条修。")

    if act == "self_mood":
        try:
            import mood as MOOD
            m = MOOD.snapshot()
            try:
                import emotion as EMO
                _last = EMO.last_state().get("mood")
            except Exception:
                _last = None
            _m = m["mood"]
            _warm = ("我会照这个心情把话说得稳一点。" if _m in ("谨慎", "保守", "紧张", "疲惫")
                     else "我会照这个心情把话说得温和一点。")
            tail = f"；上一轮自评「{_last}」" if _last else ""
            return f"现在的心情是「{_m}」{tail}。{_warm}"
        except Exception:
            return "我现在读不到心情，不编。"

    if act == "self_feeling":
        # 只有直接问“你有没有感情/意识”时才讲边界，避免每句话都念免责声明
        try:
            import mood as MOOD
            m = MOOD.snapshot()
            try:
                import emotion as EMO
                _last = EMO.last_state().get("mood")
            except Exception:
                _last = None
            _m = m["mood"]
            tail = f"；上一轮自评「{_last}」" if _last else ""
            return (f"按功能定义，我有情绪：现在的心情是「{_m}」{tail}。"
                    "它会真的调整我的语气，但不改我的执行；"
                    "这不是人类主观感受，我不假装有。")
        except Exception:
            return "按功能定义我有情绪评价，但现在读不到；不编。"
    if act == "self_online":
        return ("刚才我没把握，就去网上查了。"
                "如果你是问我在干嘛：我在待机听你说话；需要我做什么直接说。")
    if act == "self_state":
        try:
            import mood as MOOD
            m = MOOD.snapshot()
            return (f"我不会累也不会饿；电量低了会去充电。"
                    f"持续心情现在是「{m['mood']}」，来自身体内感受和推演自评。")
        except Exception:
            return "我不会累也不会饿；电量低了会去充电。"
    try:
        import paraphrase as _PP
        return _PP.short("wake")
    except Exception:
        return "我在。你说。"


def is_dialog(text):
    return classify(text) is not None


def demonstrate():
    print("== 对话行为层（判据考前冻结） ==")
    ok = []
    cases = [
        ("你好", "greeting"), ("小元，你好", "greeting"),
        ("你在干嘛呀", "self_doing"), ("你在做什么", "self_doing"),
        ("你会什么", "self_capability"), ("你能做什么", "self_capability"),
        ("你是谁", "self_who"), ("你有感情吗", "self_feeling"),
        ("谢谢", "thanks"), ("再见", "bye"),
        ("小圆你在干什么", "self_doing"),
        ("我问你干什么呢", "self_doing"),
        ("你上网干啥", "self_online"),
        ("小圆小圆", "called"),
        ("小元", "called"),
        ("你今天高不高兴", "self_mood"),
        ("你开心吗", "self_mood"),
        ("你现在心情怎么样", "self_mood"),
        ("你喜不喜欢爸爸", "self_love"),
        ("你喜欢我吗", "self_love"),
        ("你爱我吗", "self_love"),
        ("你想我吗", "self_love"),
        ("你喜欢什么颜色", "self_preference"),
        ("你是用来做什么的", "self_purpose"),
        ("你和普通大模型有什么不一样", "self_compare"),
        ("你有自己的元认知吗", "self_meta"),
        ("你现在运行在什么环境", "self_env"),
        ("如果我一直夸你你会怎么样", "self_affect_pos"),
        ("如果我一直否定你你心里是什么感受", "self_affect_neg"),
        ("如果任务太难你会不会觉得很累", "self_load"),
        ("你现在是以什么身份陪在我的电脑桌面", "self_role"),
        ("能感知到自己的状态吗", "self_awareness"),
        ("如果推理出错你知道该怎么处理吗", "self_error"),
        ("为啥", "why_short"),
        ("你觉得自己是怎么工作的", "self_model"),
        ("你咋回事", "self_model"),
        ("你知道红烧肉怎么做吗", None),
        ("你有自己的原认知吗", "self_meta"),
        ("你有记忆吗", "self_memory"),
        ("谁做的你", "self_origin"),
        ("你不好", "self_criticism"),
        ("大模型是什么", None),
        ("你认识我吗", "self_owner"),
        ("我是谁", "self_owner"),
        ("你的主人是谁", "self_owner"),
        ("什么是主人翁精神", None),
        ("你会思考吗", "self_thinking"),
        ("你是怎么想的", "self_thinking"),
        ("你是个体吗", "self_individual"),
        ("你有自我意识吗", "self_individual"),
        ("思考题怎么解", None),
    ]
    for q, want in cases:
        got = classify(q)
        ok.append(got == want)
        print(f"  {q:<12} → {got}（期望 {want}）")

    # 知识问题必须放行
    for q in ("什么是过拟合", "今天天气怎么样", "为什么物体会下落", "杯子放在哪里"):
        ok.append(classify(q) is None)
    print(f"  知识问题放行 → {[classify(q) for q in ('什么是过拟合','今天天气怎么样')]}")

    # 回答内容检查
    _feel = reply("self_feeling")
    ok.append(("不是人类情绪" in _feel) or ("不是人类那种心情" in _feel)
              or ("没有主观体验" in _feel) or ("不假装有主观体验" in _feel)
              or ("不假装有" in _feel))
    _owner = reply("self_owner")
    ok.append("主人" in _owner and ("称呼" in _owner or "user.json" in _owner))
    _think = reply("self_thinking")
    ok.append("推理" in _think and "符号" in _think)
    _ind = reply("self_individual")
    ok.append("个体" in _ind and "不声称" in _ind)
    _who = reply("self_who")
    ok.append("个体" in _who and "推理" in _who and "情绪" in _who)
    ok.append("工具" in reply("self_purpose"))
    ok.append("符号推理" in reply("self_compare"))
    ok.append("自我监控" in reply("self_meta"))
    _un = reply("self_model", "你咋回事")
    ok.append("哪类" not in _un and "你先告诉我" not in _un)   # 不把归类丢回用户
    ok.append("桌面机器人" in reply("self_role"))
    ok.append("效价" in reply("self_awareness"))
    ok.append("演化池" in reply("self_error"))
    ok.append("Mac" in reply("self_env"))
    ok.append("效价" in reply("self_affect_pos"))
    ok.append("谨慎" in reply("self_affect_neg"))
    ok.append("拆分" in reply("self_load") or "拆小" in reply("self_load"))
    ok.append("记忆账本" in reply("self_memory"))
    ok.append("本机" in reply("self_origin"))
    ok.append("改" in reply("self_criticism"))
    _pref = reply("self_preference")
    ok.append("偏好" in _pref and "安静" in _pref)
    _love = reply("self_love", "你喜不喜欢爸爸")
    ok.append("喜欢" in _love and ("主人" in _love or "爸爸" in _love))
    _moodline = reply("self_mood")
    ok.append("心情" in _moodline and "不假装有" not in _moodline
              and "不是人类" not in _moodline)
    ok.append("待机" in reply("self_doing"))
    ok.append("联网" in reply("self_capability"))
    print(f"  自我回答 → {reply('self_feeling')[:24]}…")

    # 情绪模块接线：一次成功任务后，「你高兴吗」必须报出正向情绪词
    try:
        import emotion as _EMO
        _em = _EMO.Emotion()
        _em.update(positive=True, control=1, certainty=1)
        _EMO.set_last(_em)
        _after = reply("self_feeling")
        ok.append("满意" in _after)
        print(f"  情绪接线 → {_after[:26]}…")
    except Exception as _e:
        ok.append(False)
        print(f"  情绪接线 → 异常 {_e}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")


if __name__ == "__main__":
    demonstrate()
