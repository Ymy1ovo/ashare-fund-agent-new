"""成分收益口径解析与校验。

核心原则：
1. **指数自身的收益类型 ≠ 基金合同指定的收益口径**。
   指数是价格指数，不代表合同就要求价格收益；
   指数存在全收益版本，也不代表合同采用了它。
2. 三类成分（股票指数 / 债券指数 / 现金利率）各自的口径
   必须**由合同证据明确**，缺失即 ``unknown``，禁止推断。
3. 口径不明确时**禁止进入正式计算**，只能给出阻断原因。
"""
from __future__ import annotations

from dataclasses import dataclass, field

# 股票指数口径
BASIS_PRICE = "price_return"
BASIS_TOTAL = "total_return"
BASIS_NET = "net_total_return"

# 债券指数口径
BASIS_FULL_PRICE = "full_price_return"
BASIS_NET_PRICE = "net_price_return"
BASIS_WEALTH = "wealth_return"

# 现金口径
BASIS_CASH_RATE = "cash_rate"

BASIS_UNKNOWN = "unknown"

COMPONENT_STOCK_INDEX = "index"
COMPONENT_BOND_INDEX = "bond_index"
COMPONENT_CASH = "cash"
COMPONENT_FIXED = "fixed_rate"

COMPONENT_KINDS = (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX,
                   COMPONENT_CASH, COMPONENT_FIXED)

# 每类成分允许的口径集合
ALLOWED_BASES = {
    COMPONENT_STOCK_INDEX: (BASIS_PRICE, BASIS_TOTAL, BASIS_NET),
    COMPONENT_BOND_INDEX: (BASIS_FULL_PRICE, BASIS_NET_PRICE, BASIS_WEALTH),
    COMPONENT_CASH: (BASIS_CASH_RATE,),
    COMPONENT_FIXED: (BASIS_CASH_RATE,),
}

# 口径可读名
BASIS_LABELS = {
    BASIS_PRICE: "价格指数收益",
    BASIS_TOTAL: "全收益指数收益",
    BASIS_NET: "净收益指数收益",
    BASIS_FULL_PRICE: "债券全价指数收益",
    BASIS_NET_PRICE: "债券净价指数收益",
    BASIS_WEALTH: "债券财富指数收益",
    BASIS_CASH_RATE: "现金利率收益",
    BASIS_UNKNOWN: "口径未知",
}


@dataclass
class BasisAssessment:
    """单个成分的口径判定结果。"""
    component_kind: str
    basis: str
    known: bool
    evidence_source: str | None = None
    evidence_level: str | None = None
    problems: list = field(default_factory=list)
    # 指数代码是否由合同明确指定（而非由系统挑选）
    index_code_specified_by_contract: bool = False
    index_code: str | None = None

    def as_dict(self) -> dict:
        return {
            "component_kind": self.component_kind,
            "basis": self.basis,
            "basis_label": BASIS_LABELS.get(self.basis, self.basis),
            "known": self.known,
            "evidence_source": self.evidence_source,
            "evidence_level": self.evidence_level,
            "problems": list(self.problems),
            "index_code_specified_by_contract":
                self.index_code_specified_by_contract,
            "index_code": self.index_code,
        }


def assess_component_basis(*, component_kind: str, basis: str | None,
                           index_code: str | None = None,
                           index_code_specified_by_contract: bool = False,
                           evidence_source: str | None = None,
                           evidence_level: str | None = None,
                           cash_rule: dict | None = None) -> BasisAssessment:
    """判定某成分的口径是否明确、能否用于正式计算。

    ``basis`` 为 None 或 ``unknown`` -> ``known=False``。
    现金成分额外要求计息规则完整（见 ``_check_cash_rule``）。
    """
    problems: list = []
    b = basis or BASIS_UNKNOWN

    if component_kind not in COMPONENT_KINDS:
        problems.append("未识别的成分类型: %r" % (component_kind,))
        return BasisAssessment(component_kind=component_kind, basis=b,
                               known=False, evidence_source=evidence_source,
                               evidence_level=evidence_level,
                               problems=problems,
                               index_code=index_code,
                               index_code_specified_by_contract=
                               index_code_specified_by_contract)

    if b == BASIS_UNKNOWN:
        problems.append("收益口径未知：合同未明确该成分的收益类型，"
                        "禁止推断或默认")
    elif b not in ALLOWED_BASES[component_kind]:
        problems.append("口径 %s 不适用于成分类型 %s（允许：%s）"
                        % (b, component_kind,
                           "、".join(ALLOWED_BASES[component_kind])))

    # 指数成分必须明确代码是否由合同指定
    if component_kind in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX):
        if not index_code:
            problems.append("缺少指数代码")
        elif not index_code_specified_by_contract:
            problems.append(
                "合同未指定指数代码：系统不得自动从候选指数"
                "（如 000300 / H00300 / N00300）中挑选")

    # 现金成分额外校验计息规则
    if component_kind in (COMPONENT_CASH, COMPONENT_FIXED):
        problems.extend(_check_cash_rule(cash_rule))

    known = not problems
    return BasisAssessment(
        component_kind=component_kind,
        basis=b,
        known=known,
        evidence_source=evidence_source,
        evidence_level=evidence_level,
        problems=problems,
        index_code_specified_by_contract=index_code_specified_by_contract,
        index_code=index_code,
    )


CASH_RULE_REQUIRED = ("rate_value", "day_count_basis", "compounding",
                      "tax_treatment")


def _check_cash_rule(rule: dict | None) -> list:
    """现金/固定利率成分的计息规则校验。

    必须齐备四项，缺一不可，**不得自行假设**：

    - ``rate_value``：年化利率数值（如 0.015 表示 1.5%）；
    - ``day_count_basis``：日计息基础（如 ``ACT/365``、``ACT/360``）；
    - ``compounding``：单利还是复利（``simple`` / ``compound``）；
    - ``tax_treatment``：税前还是税后（``pre_tax`` / ``after_tax``）。
    """
    if not rule:
        return ["现金成分缺少计息规则（rate_value / day_count_basis / "
                "compounding / tax_treatment），不得自行假设计算方法"]
    miss = [k for k in CASH_RULE_REQUIRED if not rule.get(k)]
    if miss:
        return ["现金成分计息规则缺失: %s" % "、".join(miss)]
    problems = []
    dcb = str(rule.get("day_count_basis", "")).upper().replace(" ", "")
    if dcb not in ("ACT/365", "ACT/360", "ACT/366"):
        problems.append("未支持的日计息基础: %r" % (rule.get("day_count_basis"),))
    comp = str(rule.get("compounding", "")).lower()
    if comp not in ("simple", "compound"):
        problems.append("未支持的计息方式: %r" % (rule.get("compounding"),))
    tax = str(rule.get("tax_treatment", "")).lower()
    if tax not in ("pre_tax", "after_tax"):
        problems.append("未支持的税务口径: %r" % (rule.get("tax_treatment"),))
    try:
        rate = float(rule.get("rate_value"))
        if not (0 <= rate < 1):
            problems.append("利率数值超出合理区间 [0,1): %r" % (rate,))
    except (TypeError, ValueError):
        problems.append("利率数值无法解析: %r" % (rule.get("rate_value"),))
    return problems


def day_count_denominator(basis: str) -> int:
    """日计息基础对应的年天数。"""
    b = str(basis).upper().replace(" ", "")
    return {"ACT/365": 365, "ACT/360": 360, "ACT/366": 366}[b]


def daily_cash_return(rule: dict) -> float:
    """按已确认的计息规则计算单日现金收益。

    单利：``rate / denom``；复利：``(1+rate) ** (1/denom) - 1``。

    调用前必须已通过 :func:`_check_cash_rule` 校验，
    否则会抛出 ``ValueError``——**不允许在规则不明时算出数字**。
    """
    problems = _check_cash_rule(rule)
    if problems:
        raise ValueError("计息规则不完整，禁止计算: " + "；".join(problems))
    rate = float(rule["rate_value"])
    denom = day_count_denominator(rule["day_count_basis"])
    if str(rule["compounding"]).lower() == "compound":
        return (1.0 + rate) ** (1.0 / denom) - 1.0
    return rate / denom


def bases_comparable(a: str, b: str) -> bool:
    """两种口径能否直接比较/混算。"""
    if a == BASIS_UNKNOWN or b == BASIS_UNKNOWN:
        return False
    return a == b


def mixed_basis_conflict(component_bases: dict) -> list:
    """检测一组成分中是否存在口径混用冲突。

    ``component_bases``：``{component_id: (component_kind, basis)}``

    规则：同类成分（同为股票指数或同为债券指数）之间口径不一致
    -> 冲突。跨类成分（股票 vs 债券 vs 现金）口径本就不同，不算冲突。
    """
    seen: dict = {}
    conflicts = []
    for cid, (kind, basis) in component_bases.items():
        if kind not in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX):
            continue
        prev = seen.get(kind)
        if prev is None:
            seen[kind] = (cid, basis)
        elif prev[1] != basis:
            conflicts.append({
                "component_kind": kind,
                "components": [prev[0], cid],
                "bases": [prev[1], basis],
                "reason": "同类成分口径不一致，禁止混用",
            })
    return conflicts


# ---------------------------------------------------------------- 口径与序列一致性
BASIS_TO_SERIES_BASIS = {
    BASIS_PRICE: (BASIS_PRICE,),
    BASIS_TOTAL: (BASIS_TOTAL,),
    BASIS_NET: (BASIS_NET,),
    BASIS_FULL_PRICE: (BASIS_FULL_PRICE,),
    BASIS_NET_PRICE: (BASIS_NET_PRICE,),
    BASIS_WEALTH: (BASIS_WEALTH,),
}


def check_series_matches_contract_basis(*, contract_basis: str | None,
                                        series_basis: str | None,
                                        index_code: str | None) -> dict:
    """校验「合同指定口径」与实际加载的行情序列口径是否一致。

    **这是本轮最关键的一致性闸门**：不允许出现
    「用 000300 价格行情算出结果，却标记为 H00300 全收益口径」。

    返回::

        {"ok": bool, "reason": str, "contract_basis":..., "series_basis":...}

    判定：
    - 合同口径缺失 -> 不 ok（无法确认）
    - 序列口径缺失 -> 不 ok（不知道拿到的是什么序列）
    - 两者不等 -> 不 ok，且明确指出不匹配
    - 现金类 -> 由调用方另行处理，不走本函数
    """
    cb = (contract_basis or "").strip() or None
    sb = (series_basis or "").strip() or None
    code = index_code or "?"

    if cb is None:
        return {"ok": False, "contract_basis": cb, "series_basis": sb,
                "reason": "%s 合同收益口径未取得，无法确认行情序列口径" % code}
    if cb == BASIS_UNKNOWN:
        return {"ok": False, "contract_basis": cb, "series_basis": sb,
                "reason": "%s 合同收益口径为 unknown，禁止计算" % code}
    if sb is None:
        return {"ok": False, "contract_basis": cb, "series_basis": sb,
                "reason": ("%s 已加载行情序列但缺少序列口径标识，"
                           "无法确认其为 %s" % (code, BASIS_LABELS.get(cb, cb)))}
    if sb == BASIS_UNKNOWN:
        return {"ok": False, "contract_basis": cb, "series_basis": sb,
                "reason": ("%s 行情序列口径为 unknown，"
                           "不能当作 %s 使用" % (code, BASIS_LABELS.get(cb, cb)))}

    allowed = BASIS_TO_SERIES_BASIS.get(cb, ())
    if sb not in allowed:
        return {
            "ok": False, "contract_basis": cb, "series_basis": sb,
            "reason": ("合同口径与行情序列不匹配：合同要求 %s（%s），"
                       "但实际可用序列为 %s（%s），"
                       "禁止用其它口径的行情冒充" % (
                           BASIS_LABELS.get(cb, cb), cb,
                           BASIS_LABELS.get(sb, sb), sb)),
        }
    return {"ok": True, "contract_basis": cb, "series_basis": sb,
            "reason": "口径一致：%s" % BASIS_LABELS.get(cb, cb)}
