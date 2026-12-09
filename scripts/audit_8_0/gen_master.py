"""生成 phase3B8_0_master_audit.md（3B-8.0.1 修订版）"""
import json
from datetime import datetime
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.audit_8_0.meta import (  # noqa: E402
    PHASE, generated_at, generation_id, input_head,
)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))

comps = F['composites']
parts = F['components']
sem = F['components_semantic']
S = F['stats']
by_cid = {}
for c in sem:
    by_cid.setdefault(c['composite_id'], []).append(c)

KIND_CN = {'index': '股票指数', 'bond_index': '债券指数',
           'cash': '现金利率', 'fixed_rate': '固定收益率加项'}

def fcode(name):
    return (name or '').split()[0]


L = []
A = L.append
A('# 阶段3B-8.0 复合基准总审计（15 只基金）')
A('')
A('**输入 HEAD**：`%s`' % input_head())
A('**生成时间**：%s' % generated_at())
A('**修订版本**：%s' % generation_id())
A('**报告批次**：%s' % generation_id())
A('**生成ID**：`%s`' % generation_id())
A('**数据源**：`data/fund_agent.db`（只读 `mode=ro`）')
A('')
A('---')
A('')
A('## 〇、3B-8.0.1 三项纠错说明')
A('')
A('本版修正上一版三处事实错误，**结论方向不变**（仍为 0/15 可复现）。')
A('')
A('### 纠错 1：000051 的 1% 不是权重，是固定年收益率加项')
A('')
A('| 项 | 上一版（错） | 本版（正确） |')
A('| --- | --- | --- |')
A('| 1% 的性质 | `fixed_rate` **权重成分** | **固定年收益率加项**（`is_weight=False`） |')
A('| 权重合计 | 0.95 + 0.01 = **96%**，判为「权重错误」 | 剔除加项后 **95%**，判为「公式结构特殊 + 证据缺口」 |')
A('| 异常归类 | A 类权重登记错误 | **B 类特殊公式结构** |')
A('')
A('原文：`沪深300指数收益率×95%＋1%（指年收益率，评价时应按期间折算）`')
A('')
A('**1% 是年化收益率加项，不是 1% 的投资权重。** 不得补成 5%，不得当权重归一化。')
A('')
A('期间折算规则（是否 ACT/365、是否复利、按实际天数还是月度）'
  '**原文未给出，保持 `unknown`**，需下一轮核验。')
A('')
A('### 纠错 2：519066 的 000012 是债券指数，不是股票指数')
A('')
A('| 项 | 上一版（错） | 本版（正确） |')
A('| --- | --- | --- |')
A('| 000012 分类 | 股票指数（沿用数据库 `component_type=index`） | **债券指数** |')
A('| 依据 | 无（直接采信库内字段） | 指数名「上证国债指数」+ 归档合同证据标注 `bond_index` |')
A('| 股票指数成分数 | 18 | **17** |')
A('| 债券指数成分数 | 5 | **6** |')
A('')
A('**数据库原值未改**：`component_type` 仍是 `index`。'
  '本版新增审计层字段 `semantic_component_kind` 做语义分类，'
  '并在报告中**同时列出两个值**，不伪装数据库已修复。')
A('')
A('### 纠错 3：001938 旧版与现行公式必须分别列示')
A('')
A('| 项 | 上一版（错） | 本版（正确） |')
A('| --- | --- | --- |')
A('| 公式表述 | 「库内登记中证500，与任务描述中证800 **冲突**」 | **不冲突**：库内是旧版未更新，公告证明已变更为中证800 |')
A('| 版本处理 | 混为一条 | **旧版 / 现行版分别列示** |')
A('')
A('详见第七节与 `phase3B8_0_timeline_audit.md`。')
A('')
A('## 〇b、3B-8.0.1.1 官方证据回填（本轮重点）')
A('')
A('上一版**系统性遗漏了已归档的官方证据**，把 3 只基金误判为「零官方证据」。')
A('本轮复用 `phase3B6_2_3_4_4_0` 与 `phase3B6_2_3_4_2_0` 已归档材料，'
  '全部重新核算 SHA256。')
A('')
A('| 基金 | 上一版认定 | 本版核实 | 官方证据 |')
A('| --- | --- | --- | --- |')
A('| 001938 | 无官方文件 | **2 个版本、4 份 L1 文档** | 现任合同 p51-52、招募书 p54、2025 年报 p8、2026 中报 p7 |')
A('| 050002 | 无官方文件 | **1 个版本、6 份 L1 文档** | 现行合同 + 5 份招募书 |')
A('| 519066 | 无官方文件 | **2 个版本、3 份 L1 文档** | 现行合同 p62、招募书 ×2 |')
A('')
A('**13 份官方文档的 SHA256 全部复核通过（13/13）。**')
A('')
A('由此带来的关键更正：')
A('')
A('| 项 | 上一版 | 本版 |')
A('| --- | --- | --- |')
A('| 001938 现行权重 | unknown | **90% / 10%（合同 p51-52）** |')
A('| 001938 现行债券代码 | unknown | **H11009** |')
A('| 001938 现行合同是否已提取 | 否 | **是（已有提取结果）** |')
A('| 001938 旧版官方原文 | 未归档 | **2025 年报 p8、2026 中报 p7 已归档** |')
A('| 001938 权重证据 | 缺失 | **已取得** |')
A('')
A('**但下列项目仍然保持未知，不因本轮回填而解除：**')
A('')
A('| 项 | 状态 |')
A('| --- | --- |')
A('| 收益口径（价格/全收益/净收益、净价/全价/财富） | **仍为 `unknown`** |')
A('| 001938 旧版生效日 | **`unknown`** |')
A('| 001938 旧版结束日 | **`null`** |')
A('| 2026-10-30 合同的法律适用状态 | **`unknown`** |')
A('| 历史版本完整时间线 | **仍未闭合** |')
A('')
A('> **取得公式与权重证据 ≠ 具备完整历史回测条件。**')
A('> 口径未知意味着这些权重暂时仍不能用于正式基准计算。')
A('')
A('## 一、核心结论')
A('')
A('> **15 只基金中，能够凭借已归档官方证据完整、准确、按历史日期复现的数量为 `0`。**')
A('')
A('**四种覆盖率必须分开看，不可混为一个百分比：**')
A('')
A('| 口径 | 数值 | 分母 | 是否严格覆盖率 |')
A('| --- | ---: | ---: | --- |')
C = F['coverage']
A('| ① 静态数据库字段证据 | **0** | 34 条 | **是**（0%） |')
A('| ② 已归档官方文件 | **%d 份 L1** | — | **是**（SHA256 100%% 通过） |'
  % C['documents_total'])
A('| ③ 按版本×成分的官方权重证据 | **%d 个条目** | — | **否**（无匹配分母） |'
  % C['official_component_entries'])
A('| ④ 有明确生效日期的版本 | **%d** | %d 个版本 | **是**（%.0f%%） |'
  % (C['versions_with_effective_date'], C['versions_total'],
     C['versions_eff_ratio'] * 100))
A('| ⑤ 时间线完整 | **0** | 15 只基金 | **是**（0%） |')
A('')
A('> **11 与 34 不是同一统计单位**：34 是静态数据库成分记录，')
A('> 11 是「版本×成分」条目（同一成分在多版本中重复计数）。')
A('> 因此 **11/34 不作为覆盖率**，只作数量对照。')
A('')
A('**其他基础事实：**')
A('')
A('| 项 | 现状 |')
A('| --- | --- |')
A('| 有官方文档的基金 | **3 / 15** |')
A('| 官方文档总数 | **13 份**，SHA256 全部通过 |')
A('| 静态权重证据 | **34/34 条**均为解析说明 |')
A('| 权重有效期（静态表） | **34/34 条** `weight_effective_from` 为 `NULL` |')
A('| 指数收益口径 | **10/10 个** `return_basis` 为 `unknown` |')
A('| TR 指数准入 | **12/12 个** `formal_series_admitted = 0` |')
A('| 官方映射文档 | **0/12 个** |')
A('')
A('## 二、15 只基金逐只审计表')
A('')
A('| # | 代码 | 名称 | 成分构成（语义分类） | 权重合计 | 能否复现 | 备注 |')
A('| ---: | --- | --- | --- | ---: | --- | --- |')
for i, c in enumerate(comps, 1):
    cid = c['composite_id']
    cs = by_cid.get(cid, [])
    weight_cs = [x for x in cs if x['semantic_component_kind'] != 'fixed_rate'
                 or x['index_code'] or x['component_label'] != 'fixed_rate']
    # 权重合计：剔除固定收益率加项
    tot = F['stats']['weight_sum_excluding_addon'].get(str(cid), 0)
    desc = ' + '.join('%s %.0f%%' % (
        KIND_CN.get(x['semantic_component_kind'],
                    x['semantic_component_kind']),
        (x['weight'] or 0) * 100) for x in cs)
    note = ''
    if cid == 16:
        note = '**含固定年收益率加项**'
    if cid == 27:
        note = '旧版/现行版需分别列示'
    if cid == 30:
        note = '含债券指数(000012)'
    tot_disp = ('**95%（资产）**' if cid == 16 else '%.2f%%' % (tot * 100))
    A('| %d | %s | %s | %s | %s | **否** | %s |' % (
        i, fcode(c['benchmark_name']),
        (c['benchmark_name'] or '')[7:], desc, tot_disp, note))
A('')
A('## 三、成分分类统计（数据库原值 vs 审计语义）')
A('')
A('| 成分类型 | 数据库原值 | 审计语义分类 | 差异 |')
A('| --- | ---: | ---: | --- |')
db_c = S['db_component_type_counts']
sm_c = S['semantic_kind_counts']
for k in ('index', 'bond_index', 'cash', 'fixed_rate'):
    d0 = db_c.get(k, 0)
    s0 = sm_c.get(k, 0)
    diff = s0 - d0
    A('| %s | %d | %d | %s |' % (
        KIND_CN.get(k, k), d0, s0,
        ('**%+d**' % diff) if diff else '一致'))
A('| **合计** | **%d** | **%d** | — |' % (S['component_total'],
                                          S['component_total']))
A('')
A('**重分类明细**：')
A('')
A('| 成分ID | 所属基金 | 指数代码 | 数据库类型 | 审计语义 | 依据 |')
A('| ---: | ---: | --- | --- | --- | --- |')
for x in S['semantic_reclassified']:
    A('| %s | %s | %s | `%s` | **`%s`** | %s |' % (
        x['component_id'], x['composite_id'], x['index_code'],
        x['db_type'], x['semantic_type'], x['reason']))
A('')
A('## 四、权重合计异常（重新分类）')
A('')
A('| 基金 | 原样合计 | 剔除加项后 | 分类 | 说明 |')
A('| --- | ---: | ---: | --- | --- |')
for x in S['weight_anomaly_classification']:
    A('| %s | %.2f%% | %.2f%% | **`%s`** | %s |' % (
        fcode([c for c in comps
               if c['composite_id'] == x['composite_id']][0]['benchmark_name']),
        x['weight_sum_asis'] * 100,
        x['weight_sum_after_addon_removal'] * 100,
        x['class'], x['description']))
A('')
A('> **重要**：上一版把 000051 列为「权重合计异常（登记错误）」。')
A('> 本版纠正为 **B 类特殊公式结构**——原文确实没写满 100%，'
  '但这不是登记错误，而是**原文未交代剩余 5% 的去向**，属证据缺口。')
A('')
A('按分类统计：')
A('')
A('| 分类 | 数量 | 含义 |')
A('| --- | ---: | --- |')
cls_cnt = {}
for x in S['weight_anomaly_classification']:
    cls_cnt[x['class']] = cls_cnt.get(x['class'], 0) + 1
A('| A 权重登记错误 | %d | 语义修正后恢复 100%% |' % cls_cnt.get('A_weight_registration_error', 0))
A('| B 特殊公式结构 | %d | 含固定收益率加项，原文未写满 |' % cls_cnt.get('B_special_formula_structure', 0))
A('| C 真实权重错误 | %d | 无加项却不为 100%% |' % cls_cnt.get('C_weight_sum_error', 0))
A('')
A('## 五、逐只结论')
A('')
for c in comps:
    cid = c['composite_id']
    cs = by_cid.get(cid, [])
    A('### %s %s' % (fcode(c['benchmark_name']),
                     (c['benchmark_name'] or '')[7:]))
    A('')
    A('**库内公式**：%s' % (c['benchmark_raw_text'] or '(空)'))
    A('')
    A('| 成分 | 审计语义类型 | 数据库类型 | 指数代码 | 权重 |')
    A('| --- | --- | --- | --- | ---: |')
    for x in cs:
        mark = ' **(重分类)**' if x['semantic_differs_from_db'] else ''
        is_addon = (x['composite_id'] == 16
                    and x['component_type'] == 'fixed_rate')
        wdisp = ('**年收益率加项 1%**' if is_addon
                 else '%.0f%%' % ((x['weight'] or 0) * 100))
        A('| %s | %s%s | `%s` | %s | %s |' % (
            x['component_label'] or '-',
            KIND_CN.get(x['semantic_component_kind'],
                        x['semantic_component_kind']), mark,
            x['db_component_type'],
            x['index_code'] or '**无**', wdisp))
    A('')
    tot_sem = F['stats']['weight_sum_excluding_addon'].get(str(cid), 0)
    tot_db = F['stats']['weight_sum_asis_db'].get(str(cid), 0)
    if cid == 16:
        A('**数据库原始存储**：`component_type=fixed_rate`，`weight=0.01`（原值未改）')
        A('')
        A('**审计语义**：该 0.01 **不是投资权重**，而是**固定年收益率加项**。')
        A('')
        A('**可识别的资产权重部分**：**%.2f%%**（仅沪深300 一条）' % (tot_sem * 100))
        A('')
        A('> **原样的 96% 不是「投资权重合计」**，它是「资产权重 95% + 一个'
          '年收益率加项 1%」被错误相加的结果。'
          '**不得称之为权重合计**，也不得据此判定权重错误。')
        A('')
        A('**剩余 %.0f%% 的去向**：`unknown`（原文未交代）' % ((1 - tot_sem) * 100))
        A('')
        A('**年收益率加项期间折算规则**：`unknown`')
    else:
        A('**权重合计**：%.2f%%' % (tot_sem * 100))
    if cid == 16:
        A('')
        A('**特殊说明**：1%% 为固定年收益率加项，不是权重；'
          '剩余 %.0f%% 原文未交代，属证据缺口。' % ((1 - tot_sem) * 100))
    A('')
    A('**能否完整复现**：**否**')
    A('')
    A('---')
    A('')
A('## 六、不可复现的统一原因')
A('')
A('三条主线，与上一版一致，纠错未改变这些结论：')
A('')
A('1. **权重证据层**：34/34 条为解析说明，非官方文件；')
A('2. **收益口径层**：10/10 指数 `return_basis=unknown`；')
A('3. **时间维度层**：权重区间全空、无 `benchmark_version` 表。')
A('')
A('## 七、001938 版本分别列示（据官方证据登记册）')
A('')
R = F['official_evidence_registry']['001938']
v_old = [x for x in R['versions'] if '旧版' in x['role']][0]
v_cur = [x for x in R['versions'] if '现行' in x['role']][0]
A('| 项 | 旧版（历史） | 现行版（2026-11-30 起） |')
A('| --- | --- | --- |')
A('| 完整公式 | %s | %s |' % (v_old['formula'], v_cur['formula']))
A('| 股票成分 | 中证500指数（`000905`） | 中证800指数（`000906`） |')
A('| 债券成分 | 中证综合债券指数（代码 **`unknown`**） | 中证综合债指数（代码 **`H11009`**） |')
A('| 权重 | **90%% / 10%%**（官方定期报告） | **90%% / 10%%**（现行合同 p51-52） |')
A('| 权重证据等级 | `L1` | `L1` |')
A('| 生效日期 | **`unknown`** | **`%s`** |' % v_cur['effective_from'])
A('| 结束日期 | **`null`** | `null`（现行） |')
A('| 证据等级 | `L1` | `L1` |')
A('')
A('**官方文件与页码**：')
A('')
A('| 版本 | 文件 | 页码 | 披露日 | SHA256 一致 |')
A('| --- | --- | --- | --- | --- |')
for d in v_old['documents']:
    A('| 旧版 | `%s` | p%s | %s | **%s** |' % (
        d['file_name'], d.get('page') or '—',
        d.get('publish_date') or '—',
        '✅' if d['sha256_match'] else '❌'))
for d in v_cur['documents']:
    A('| 现行 | `%s` | p%s | %s | **%s** |' % (
        d['file_name'], d.get('page') or '—',
        d.get('publish_date') or '—',
        '✅' if d['sha256_match'] else '❌'))
A('')
A('**现行合同原文（p51）**：')
A('')
for d in v_cur['documents']:
    if d.get('quote') and d.get('page') == 51:
        A('> `%s`' % d['quote'])
A('')
A('**旧版定期报告原文**：')
A('')
for d in v_old['documents']:
    if d.get('quote'):
        A('> `%s` — %s p%s' % (d['quote'], d['file_name'], d.get('page')))
A('')
A('### 7.1 2026-10-30 合同')
A('')
c = R['contract_20261030']
A('| 项 | 值 |')
A('| --- | --- |')
A('| 是否含新公式 | **是** |')
A('| 2026-11-30 之前的法律适用状态 | **`unknown`** |')
A('| SHA256 一致 | **%s** |' % ('✅' if c['doc']['sha256_match'] else '❌'))
A('')
A('> %s' % c['note'])
A('')
A('**禁止事项**：')
A('')
for x in c['must_not_do']:
    A('- %s' % x)
A('')
A('### 7.2 仍未解决')
A('')
A('| 项 | 状态 |')
A('| --- | --- |')
A('| 收益口径（两条成分） | **`unknown`** |')
A('| 旧版生效日期 | **`unknown`** |')
A('| 旧版结束日期 | **`null`** |')
A('| 2026-10-30 合同法律适用状态 | **`unknown`** |')
A('| 旧版中证综合债券指数代码 | **`unknown`** |')
A('')
A('## 八、结论')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 可完整复现基金数 | **0 / 15** |')
A('| 静态数据库权重证据 | **0 / 34**（无一条直接引用官方文件） |')
A('| 有官方文件的基金 | **3 / 15**（13 份 L1 文档，SHA256 全过） |')
A('| 按版本×成分的官方权重证据 | **11 个条目**（与 34 不同口径，见下） |')
A('| 缺少权重有效期（静态表） | 34 / 34 |')
A('| 缺少指数收益口径 | 15 / 15（全部成分口径 unknown） |')
A('| 完整历史时间线 | **0 / 15** |')
A('| 正式可计算复合基准 | **0 / 15** |')
A('| 成分总数（不变） | **34** |')
A('| 股票指数成分（语义） | **17**（原报 18） |')
A('| 债券指数成分（语义） | **6**（原报 5） |')
A('| 权重异常（A 类登记错误） | **0** |')
A('| 权重异常（B 类特殊结构） | **1**（000051） |')
A('')
A('> **11 与 34 不是同一统计单位。** 34 是静态数据库成分记录数；')
A('> 11 是「版本×成分」条目数（3 只基金、5 个版本累计）。')
A('> 两者分母不匹配，**不得**把 11/34=32.4% 包装成严格覆盖率，')
A('> 只能作为「数量对照」呈现。')
A('')
A('> **纠错不改变「0/15 可复现」的结论**，但改变了三处事实的定性。')
A('> 缺口的严重程度没有减轻，反而更清楚了：')
A('> 000051 的问题是原文没写满，519066 的问题是库内类型标记错误，')
A('> 001938 的问题是数据库滞后于公告。')
A('')
(OUT / 'phase3B8_0_master_audit.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('master_audit 已重新生成')
