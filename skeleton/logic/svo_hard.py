"""
svo_hard.py —— 难句测试：词可能都在词表里，但结构/辖域超纲

八句：
  1 所有苹果不都是水果          <- 全在词表，但 不 / 所有 的辖域
  2 苹果可能不在桌子上面        <- 模态 + 否定辖域
  3 苹果和梨都是水果            <- 并列
  4 苹果是水果是蔬菜            <- 花园小径 / 歧义
  5 被张三借走的那本书是图书馆的 <- 被字句 + 关系从句 + 的
  6 系统把用户提交的订单里超过三件没付款的全部取消了 <- 把字句 + 从句 + 量化
  7 如果服务器十分钟内没收到心跳包就自动重启 <- 条件 + 时间
  8 The committee that reviewed the proposal rejected it after a long debate. <- 英文关系从句

判定：
  正确 / 解析但辖域错（静默错） / 直接失败（词表外或无树）
"""
import svo


def fmt(r):
    if "quant" in r:
        return r["form"]
    s = f"{r['p']}({r['s']}, {r['o']})" if r["o"] else f"{r['p']}({r['s']})"
    if r["neg"]:
        s = "¬" + s
    if r["mod"] == "dia":
        s = "◇" + s
    if r["mod"] == "box":
        s = "□" + s
    return s


CASES = [
    ("所有苹果不都是水果", "¬∀x.(apple(x) → is_a(x, fruit))", "scope"),
    ("苹果可能不在桌子上面", "◇¬located_at(apple, table_top)", "ok"),
    ("苹果和梨都是水果", "is_a(apple,fruit) ∧ is_a(pear,fruit)", "fail"),
    ("苹果是水果是蔬菜", "歧义/不合法", "fail"),
    ("被张三借走的那本书是图书馆的", "属于(ιx.(书(x)∧借走(张三,x)), 图书馆)", "fail"),
    ("系统把用户提交的订单里超过三件没付款的全部取消了", "取消(系统, {订单|...})", "fail"),
    ("如果服务器十分钟内没收到心跳包就自动重启", "如果(未收到心跳, 重启(服务器))", "fail"),
    ("The committee that reviewed the proposal rejected it after a long debate.",
     "reject(committee, it)", "fail"),
]

if __name__ == "__main__":
    print("=" * 100)
    print(f"{'难句':<44}{'产出':<40}{'判定'}")
    print("=" * 100)
    correct = silent = loud = ambiguous = 0
    for text, gold, expect in CASES:
        r, err = svo.parse_svo(text)
        if r is None:
            out = err
            verdict = "直接失败"
            loud += 1
        elif r.get("scope_ambiguous"):
            out = " / ".join(r["readings"])
            verdict = "标记歧义"
            ambiguous += 1
        else:
            out = fmt(r)
            if expect == "ok":
                verdict = "正确"
                correct += 1
            else:
                verdict = "解析，但辖域错"
                silent += 1
        print(f"{text[:42]:<44}{out[:38]:<40}{verdict}")

    print("=" * 100)
    print(f"正确 {correct}/{len(CASES)}   标记歧义 {ambiguous}/{len(CASES)}   "
          f"静默错 {silent}/{len(CASES)}   直接失败 {loud}/{len(CASES)}")
    print("\n读法")
    print("  '所有苹果不都是水果' 现在不硬给一个读法，而是标成辖域歧义：")
    print("    ¬∀（不是所有） / ∀¬（所有都不）。")
    print("  这不是修好了语义，是把静默错变成了响的缺口。")
    print("  并列、关系从句、把字句、条件、英文：直接失败，至少不骗人。")
