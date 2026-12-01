# 阶段3B-6.2.3.2.2.0.3 起点填充数值比较非有限值边界修复

> **只修一个函数：`_numeric()` 对非有限值的处理。
> 7 字段检测、三态判定、`strip_padding()` 逻辑一行未动。**

**本轮任务基线 HEAD**：`d29507b85657bbcabe08a26ea0bcc0c4411b19d3`
**上一阶段**：3B-6.2.3.2.2.0.2（旧报告 SUPERSEDED 标记 + 起点填充 7 字段严格三态）

---

## 1. 缺陷

修复前：

```python
if isinstance(value, (int, float)):
    f = float(value)
    return _UNPARSEABLE if f != f else f   # 只排除 NaN
```

| 缺陷 | 后果 |
| --- | --- |
| 只判 `f != f`（NaN） | 正无穷、负无穷被当作**有效数值** |
| `float(10**400)` 未捕获 `OverflowError` | 直接抛异常崩溃，不是返回 `_UNPARSEABLE` |
| `float()` 的 `TypeError` 未捕获 | 异常输入崩溃 |

### 1.1 实测：旧实现会把 inf 判成「已确认填充」

用旧实现跑同一批输入（`D:\ymy\Temp\mutate_check.py`）：

| 输入 | 旧实现判定 | 应有判定 |
| --- | --- | --- |
| 两侧 `close = inf` | **`confirmed_start_padding`** ← 错误 | `insufficient_fields` |
| 两侧 `close = -inf` | **`confirmed_start_padding`** ← 错误 | `insufficient_fields` |
| 一侧 `close = "inf"` 一侧有限值 | `not_confirmed` | `insufficient_fields` |
| 两侧 `tradingVol = 10**400` | **抛 `OverflowError` 崩溃** | `insufficient_fields` |

**核心风险**：两侧都是 `inf` 时 `inf == inf` 为 `True`，旧实现会把它当成「数值完全一致」，
从而把一条**根本不可比的记录**判定为「已确认的起点填充」。这是本次必须修的边界。

---

## 2. 修复

```python
def _numeric(value):
    """把字段值规范化为 float；无法解析、类型异常或**非有限值**返回 _UNPARSEABLE。

    非有限值包含 NaN、正无穷、负无穷——它们不是可比对的行情数值，
    一律按「无法解析」处理，不得参与相等判定。
    """
    if isinstance(value, bool):
        return _UNPARSEABLE
    if isinstance(value, (int, float)):
        try:
            f = float(value)
        except (ValueError, TypeError, OverflowError):
            return _UNPARSEABLE
        return f if math.isfinite(f) else _UNPARSEABLE
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return _UNPARSEABLE
        try:
            f = float(s)
        except (ValueError, TypeError, OverflowError):
            return _UNPARSEABLE
        return f if math.isfinite(f) else _UNPARSEABLE
    return _UNPARSEABLE
```

| 修复点 | 实现 |
| --- | --- |
| 数值有效性 | `math.isfinite(f)` 取代 `f != f` |
| NaN / +inf / -inf | 全部返回 `_UNPARSEABLE` |
| 溢出整数 | 捕获 `OverflowError` → `_UNPARSEABLE` |
| 类型异常 | 捕获 `TypeError` → `_UNPARSEABLE` |
| 解析失败 | 捕获 `ValueError` → `_UNPARSEABLE` |

### 2.1 未改变的部分

| 项 | 状态 |
| --- | --- |
| `KEY_PADDING_FIELDS`（7 字段） | 未改 |
| `detect_start_padding()` 三态判定逻辑 | 未改 |
| `_compare_field()` 五种判定 | 未改 |
| `strip_padding()` 只剔 `confirmed_start_padding` | 未改 |
| `bool` 按类型异常处理 | 未改 |
| 两侧同为 `null` → `equal_null` | 未改 |

**非有限值走的是 `unparseable` 分支，最终落到 `insufficient_fields`**——
与「字段缺失」同一条路径，不新增第四种状态。

---

## 3. 修复后行为

### 3.1 `_numeric()` 实测

| 输入 | 结果 |
| --- | --- |
| `"inf"` / `"-inf"` / `"Inf"` / `"INF"` / `"+inf"` | `_UNPARSEABLE` |
| `"infinity"` / `"-infinity"` / `"Infinity"` | `_UNPARSEABLE` |
| `"nan"` / `"NaN"` / `"-nan"` | `_UNPARSEABLE` |
| `"1e400"` / `"-1e400"` / `"1e1000"` | `_UNPARSEABLE` |
| `float("inf")` / `float("-inf")` / `float("nan")` | `_UNPARSEABLE` |
| `10**400` / `-(10**400)` | `_UNPARSEABLE`（不崩溃） |
| `1` / `2.5` / `"1.5"` / `" 2 "` / `"-3"` / `"1e3"` | 正常数值 |
| `1e308` / `1.7976931348623157e308` | **正常数值**（有限极值不误杀） |
| `True` / `False` / `[]` / `{}` / `()` / `object()` | `_UNPARSEABLE` |

### 3.2 七字段判定实测

| 场景 | 判定 |
| --- | --- |
| 两侧 `close = inf` | **`insufficient_fields`**（旧实现为 `confirmed_start_padding`） |
| 两侧 `close = -inf` | **`insufficient_fields`** |
| 两侧 `close = nan` | **`insufficient_fields`** |
| 一侧 `inf` 一侧有限值 | `insufficient_fields`（归为无法解析，不是 `different`） |
| 7 字段全为 `inf` | `insufficient_fields`，`unparseable_fields` 含全部 7 项 |
| 两侧 `tradingVol = 10**400` | `insufficient_fields`（不再崩溃） |
| 7 字段全为有限且相同 | **`confirmed_start_padding`**（正常路径未被收紧过度） |

---

## 4. 真实数据结果不变

### 4.1 12 只候选

| 结果 | 数量 |
| --- | --- |
| `confirmed_start_padding` | **12** |
| `not_confirmed` | 0 |
| `insufficient_fields` | 0 |
| **剔除总数** | **12**（每只 1 条） |

**与上一轮完全一致**：`padding_date` 全为 `20040101`，`copied_from` 与
`start_padding_recheck` 记录逐条相符。

### 4.2 三组已验证案例 + 真实交易日对照

| 案例 | 起点 | 复制自 | 判定 |
| --- | --- | --- | --- |
| 2005 元旦 | `20050101` | `20050104` | `confirmed_start_padding` ✅ |
| 2024 元旦 | `20240101` | `20240102` | `confirmed_start_padding` ✅ |
| 2024 周六 | `20240302` | `20240304` | `confirmed_start_padding` ✅ |
| 真实交易日 | `20240102` | — | `not_confirmed` ✅ |

### 4.3 真实证据不含非有限值

对 12 只候选的**全部 53,000+ 条真实行情记录**扫描 7 个关键字段，
**非有限值数量为 0**。本次修复不改变任何真实数据判定。

---

## 5. 语义门禁（未改变）

| 结论 | 状态 |
| --- | --- |
| 12 只指数实际逐日发布状态 | **全部 `unknown`** |
| `published` / `confirmed_not_published` | **均无证据支撑** |
| T4 / T5 | **0 / 0** |

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

---

## 6. 数据与原始证据保护

| 项 | 值 | 结果 |
| --- | --- | --- |
| SSE 日历 | **1,096** | ✅ |
| SZSE 日历 | **8,034** | ✅ |
| `market_calendar_day` | **9,130** | ✅ |
| `cal_source` | **7** | ✅ |
| `index_publication_calendar` | **0** | ✅ |
| `tr_index_daily_raw` | **55,942** | ✅ |
| `index_daily` | **50,603** | ✅ |
| `index_daily` 指纹 | `dbbd07c1…f1e61f6` | ✅ |
| `H20184` 异常零值 | **`0.0`** | ✅ |
| 深交所 264 份原始响应 SHA | **不变** | ✅ |
| 原有 34 份证据 SHA | **不变** | ✅ |
| 本轮 56 份官方响应 SHA | **不变（未重新抓取）** | ✅ |
| `integrity_check` | **ok** | ✅ |
| `foreign_key_check` | **0** | ✅ |

**未重新抓取任何官方数据，未修改数据库与已有证据。**

---

## 7. 修改文件清单

| 文件 | 类型 |
| --- | --- |
| `scripts/audit_3b6_2_3_2_2_0_publication.py` | 修改（`_numeric()` 非有限值 + 异常捕获） |
| `tests/test_3b6_2_3_2_2_0_3_nonfinite_boundary.py` | 新增（67 项专项测试） |
| `reports/phase3B6_2_3_2_2_0_3_nonfinite_boundary_fix.md` | 新增（本报告） |
| `reports/evidence/phase3B6_2_3_2_2_0_3/pytest_special_output.txt` | 新增（专项日志） |
| `reports/evidence/phase3B6_2_3_2_2_0_3/pytest_full_output.txt` | 新增（全量日志） |
| `CHANGELOG.md` | 修改 |

---

## 8. 测试结果

### 8.1 专项测试

| 项目 | 值 |
| --- | --- |
| 测试文件 | 10 个（含本轮新增 67 项） |
| 结果 | **369 passed / 0 failed / 0 skipped** |
| 日志 | `reports/evidence/phase3B6_2_3_2_2_0_3/pytest_special_output.txt` |

### 8.2 全量 pytest

| 项目 | 值 |
| --- | --- |
| `collected` | **3,550 items** |
| 结果 | **3,550 passed / 0 failed / 0 skipped** |
| 日志 | `reports/evidence/phase3B6_2_3_2_2_0_3/pytest_full_output.txt` |

两份日志来自**同一个最终 HEAD**。

### 8.3 本轮新增 67 项测试覆盖

| # | 覆盖点 | 数量 |
| ---: | --- | ---: |
| 1 | 正/负无穷与 NaN 的**字符串**形式 → `_UNPARSEABLE` | 19 参数 |
| 2 | 正/负无穷与 NaN 的**浮点数**形式 → `_UNPARSEABLE` | 3 参数 |
| 3 | 超大整数溢出 → `_UNPARSEABLE`（且先验证确实抛 `OverflowError`） | 1 |
| 4 | 有限极值 `1e308` / `float.max` 不被误杀 | 1 |
| 5 | `bool` 与非数值类型仍 `_UNPARSEABLE` | 2 |
| 6 | 有限数值比较规则不变（11 组） | 11 参数 |
| 7 | 非有限值出现在关键字段 → `insufficient_fields` | 7 参数 |
| 8 | **两侧同为 `inf` / `nan` 仍 `insufficient_fields`**（核心） | 2 |
| 9 | 7 字段全非有限 → `insufficient_fields` | 1 |
| 10 | 溢出整数不得判 `confirmed` | 1 |
| 11 | 有限数值全一致仍判 `confirmed` | 1 |
| 12 | 一侧 inf 一侧有限值 → `insufficient_fields` | 1 |
| 13 | `strip_padding()` 不剔除 `insufficient_fields` | 2 |
| 14 | 三组已验证案例 + 真实交易日对照不变 | 4 |
| 15 | 12 只候选结果逐条与 JSON 一致 | 1 |
| 16 | 真实证据不含非有限值 | 1 |
| 17 | 语义门禁 / T4T5 / 门禁关闭 | 2 |
| 18 | 56 份 + 264 份 + 34 份证据 SHA 不变 | 4 |
| 19 | 数据库指纹与完整性 | 3 |
| 20 | **回归：确认 `math.isfinite` 已取代 `f != f`，且捕获三类异常** | 1 |

**测试全部调用真实函数/真实数据库/真实原始响应。**

---

## 9. 本轮不做什么

- 不重新抓取任何官方数据；
- 不修改数据库、不修改已有证据文件；
- 不改变 7 字段检测、三态判定、`strip_padding()` 逻辑；
- 不改变 12 只候选的实际发布状态结论（仍全部 `unknown`）；
- 不进入下一阶段。
