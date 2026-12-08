"""determined 语境分类：按完整句义判定，不用固定字符窗口。

四类判定：
    assertion       —— 肯定性统计结论（当前有效字段出现即为错误）
    history         —— 历史修正留痕
    forbidden_use   —— 禁止用途说明（列举"不得如何使用"）
    negation        —— 否定性语境（"不得…把…升级为"）
"""
from __future__ import annotations

import re

# 否定/禁止语气词
NEG_TOKENS = ("不得", "不能", "禁止", "严禁", "不应", "切勿", "不可")

# 句界（中英文）
_SENT_SPLIT = re.compile(r"[。；\n]")


def _sentence_at(text: str, pos: int) -> str:
    """取 pos 所在的完整句子（以 。；换行 切分）。"""
    start = 0
    for m in _SENT_SPLIT.finditer(text):
        if m.start() <= pos:
            start = m.end()
        else:
            end = m.start()
            return text[start:end + 1]
    return text[start:]


def classify_determined(text: str, path: str = "") -> list:
    """返回该文本中每处 determined 的分类结果。

    每个元素：
        {"pos": int, "sentence": str, "kind": str, "reason": str}
    """
    out = []
    for m in re.finditer("determined", text):
        sent = _sentence_at(text, m.start())
        neg = [t for t in NEG_TOKENS if t in sent]
        # 禁止用途：句中明确在说"不得如何使用/禁止用途"
        is_forbidden = ("forbidden_use" in path
                        or "禁止" in sent
                        or "不得" in sent and "设为" in sent)
        if neg:
            # 有否定语气 -> 否定性语境
            kind = "negation"
            reason = "所在句子含否定词：%s" % "、".join(neg)
        elif "wrong_conclusion" in path or "history" in path:
            kind = "history"
            reason = "位于 history_corrections 的历史错误结论中"
        elif is_forbidden:
            kind = "forbidden_use"
            reason = "位于禁止用途说明中"
        else:
            kind = "assertion"
            reason = "肯定性陈述，无否定语气"
        out.append({"pos": m.start(), "sentence": sent.strip(),
                    "kind": kind, "reason": reason})
    return out


def classify_all_determined(obj, path="") -> list:
    """递归遍历 dict/list，对所有字符串做 determined 分类。"""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += classify_all_determined(v, "%s.%s" % (path, k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += classify_all_determined(v, "%s[%d]" % (path, i))
    elif isinstance(obj, str):
        for r in classify_determined(obj, path):
            r["path"] = path
            out.append(r)
    return out
