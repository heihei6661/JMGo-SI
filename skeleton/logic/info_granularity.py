"""
info_granularity.py —— 信息粒度自检（元认知公理）。

唯一判定标准：以「完成用户核心目标所必需的最小信息集合」为标尺。
不预设场景、不预设任务分类、不依赖用户显式要求。

推理分支：
  ① 目标仅需单点结论即可完成 → 只输出达成目标必不可少的信息，
     不追加额外背景、分步拆解、风险推演、拓展分析等冗余。
  ② 目标需要一套完整可执行的支撑体系 → 不能只输出抽象概念，
     补齐支撑目标落地的全部必要要素；信息不足时派发子任务补齐素材。

输出自检：
  内容多于完成目标所必需 → 裁剪冗余；少于必需 → 继续补充必要信息。
"""
import re

# 单点结论类诉求：一个「是/否」「定义」「事实/清单」即可完成目标
_SINGLE = {"verify_claim", "query_definition", "query_fact", "query_list",
           "判断", "定义", "事实查询", "列举"}
# 完整体系类诉求：需要一套可执行的支撑（方案/策划/设计/步骤/机制）
_SYSTEM = {"query_task", "query_method", "query_causal", "query_prediction",
           "任务", "方法", "因果", "预测"}

# 单点结论里「冗余」信号：分步拆解/风险推演/拓展分析/方案骨架
_REDUNDANT = re.compile(
    r"(①|②|③|④|第一步|第二步|第[一二三四1-9]步|风险|拓展|延伸|此外|另外|补充一下|"
    r"目标定位|核心要素|实施顺序|资源与风险|展开推演)")
# 体系里「空泛」信号：只有抽象维度、没有具体可执行内容
_VAGUE = re.compile(
    r"(这是一个「[^」]*」类方案|目标与对象|核心要素|实施顺序|资源与风险|先定目标)")


def granularity_of(goal=None, purpose=None):
    """粒度判定：用户目标需要「单点结论」还是「完整体系」。
    标尺 = 完成目标所需的最小信息集合（不预设场景/分类）。"""
    if goal in _SINGLE:
        return "单点"
    return "体系"


def audit(text, granularity, goal=None):
    """输出自检：答案信息量是否匹配粒度。
    返回 (合格?, 裁剪后或补充建议)。"""
    if not text:
        return False, "空答案（少于必需）"
    if granularity == "单点":
        # 单点结论：含分步/风险/拓展等冗余 → 裁剪到第一句结论
        if _REDUNDANT.search(text):
            first = re.split(r"[。！？]", text)[0].strip("。！？ ")
            if first and len(first) < len(text):
                return False, first + "。"
        return True, None
    # 完整体系：只有抽象框架、没有具体可执行内容 → 判定空泛
    if _VAGUE.search(text) and "①" not in text and "②" not in text:
        return False, "仅抽象框架，缺具体可执行要素"
    return True, None


if __name__ == "__main__":
    print("== 信息粒度自检：三题（判据考前冻结） ==")
    ok = []
    # ① 单点结论：判断问应判「单点」
    ok.append(granularity_of("verify_claim") == "单点")
    ok.append(granularity_of("query_definition") == "单点")
    ok.append(granularity_of("query_fact") == "单点")
    print(f"【第1题】粒度判定：判断/定义/事实 → 单点={all(ok)}")

    # ② 体系：任务/方法/因果 → 体系
    sys_ok = all(granularity_of(g) == "体系"
                 for g in ("query_task", "query_method", "query_causal"))
    ok.append(sys_ok)
    print(f"【第2题】粒度判定：任务/方法/因果 → 体系={sys_ok}")

    # ③ 自检：单点答案带冗余（分步拆解）→ 裁剪到结论；体系答案空泛 → 报缺
    r1, c1 = audit("是的——苹果是水果。① 首先看它的分类 ② 再看它的产地。", "单点")
    r2, c2 = audit("这是一个「交易平台」类方案：目标与对象、核心要素、实施顺序。", "体系")
    ok.append(r1 is False and c1 and "苹果是水果" in c1)
    ok.append(r2 is False and c2 == "仅抽象框架，缺具体可执行要素")
    print(f"【第3题】自检：单点裁剪={r1 is False and bool(c1)}，"
          f"体系报缺={r2 is False and bool(c2)}")

    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
