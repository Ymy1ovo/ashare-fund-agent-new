"""检索日志记录分类与多路径检测（纯函数，供测试与校验复用）。

把「一条 attempt 是否只对应一次实际请求」的判定集中在 classify_record()，
真实日志校验与负向测试共用同一套逻辑，避免测试内手工匹配。
"""
from __future__ import annotations

API_PATH_MARKERS = ("/ws/fund/search", "/ws/fund/list", "/ws/notice/list")


def paths_in(text) -> set:
    """返回文本中命中的 API 子路径集合（按完整子串精确匹配）。"""
    if not text:
        return set()
    return {m for m in API_PATH_MARKERS if m in str(text)}


def classify_record(rec) -> dict:
    """判定单条记录的分类。

    返回 dict：
        record_kind        : 'independent' | 'grouped' | 'invalid'
        own_paths          : 本条 URL 命中的子路径集合
        extra_paths        : note/query 中暗含的、本条 URL 之外的子路径
        reason             : 判定理由（可读）
        counts_as_independent : bool，是否计入独立请求数

    判定规则：
        1. URL 缺失、非 http(s)、含空格或「等」字样 -> invalid
        2. URL 命中 1 个子路径，且 note/query 不含其他子路径 -> independent
        3. URL 命中 0 个子路径（普通页面）：
             note/query 不含任何子路径 -> independent
             否则 -> grouped（描述里夹带了别的请求）
        4. URL 命中 >1 个子路径 -> grouped
        5. note/query 暗含本条以外的子路径 -> grouped
        6. 记录自报 record_kind='grouped' -> grouped（尊重显式标记）
    """
    url = rec.get("url") or ""
    note = rec.get("note") or ""
    query = rec.get("query") or ""
    declared = rec.get("record_kind")

    own = paths_in(url)
    extra = (paths_in(note) | paths_in(query)) - own
    extra_list = sorted(extra)

    if (not url or not str(url).startswith(("http://", "https://"))
            or " " in url or "等" in url):
        return {
            "record_kind": "invalid",
            "own_paths": sorted(own),
            "extra_paths": extra_list,
            "reason": "URL 缺失、非 http(s)、含空格或含「等」字样，无法作为单次请求",
            "counts_as_independent": False,
        }

    if declared == "grouped":
        return {
            "record_kind": "grouped",
            "own_paths": sorted(own),
            "extra_paths": extra_list,
            "reason": "记录显式标记为 grouped 批次",
            "counts_as_independent": False,
        }

    if len(own) > 1:
        return {
            "record_kind": "grouped",
            "own_paths": sorted(own),
            "extra_paths": extra_list,
            "reason": "URL 本身包含多个 API 子路径",
            "counts_as_independent": False,
        }

    if extra_list:
        return {
            "record_kind": "grouped",
            "own_paths": sorted(own),
            "extra_paths": extra_list,
            "reason": ("note/query 暗含本条以外的子路径：%s"
                       % ", ".join(extra_list)),
            "counts_as_independent": False,
        }

    return {
        "record_kind": "independent",
        "own_paths": sorted(own),
        "extra_paths": [],
        "reason": "单条记录仅对应一个 URL，且未暗含其他子路径",
        "counts_as_independent": True,
    }


def classify_all(attempts) -> dict:
    """对整份日志分类并动态统计。

    关键口径：
        - attempt_count 是**记录对象数量**，不是实际 HTTP 请求总数；
        - 只要存在 grouped 批次，其中的子路径请求数无法确定，
          因此 total_request_count 必须为 None、状态为 unknown；
        - 复核重发证据（replay）不参与此处的历史总数推导。
    """
    results = [classify_record(a) for a in attempts]
    independent = sum(1 for r in results if r["counts_as_independent"])
    grouped = sum(1 for r in results if r["record_kind"] == "grouped")
    invalid = sum(1 for r in results if r["record_kind"] == "invalid")
    total_status = "determined" if grouped == 0 and invalid == 0 else "unknown"
    return {
        "results": results,
        "attempt_count": len(attempts),
        "attempt_count_semantics": "记录对象数量，不是实际 HTTP 请求总数",
        "independent_record_count": independent,
        "grouped_batch_count": grouped,
        "invalid_record_count": invalid,
        "total_request_count": None if total_status == "unknown"
                               else independent,
        "total_request_count_status": total_status,
    }
