"""生成 phase3B8_0_master_audit.md（3B-8.0.1 修订版）"""
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))
HEAD = '3636956a917690d19038c420225848a14d5847d5'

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
A('**输入 HEAD**：`%s`' % HEAD)
A('**生成时间**：%s' % datetime.now().isoformat())
A('**修订版本**：3B-8.0.1（三项事实纠错）')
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
A('## 一、核心结论')
A('')
A('> **15 只基金中，能够凭借已归档官方证据完整、准确、按历史日期复现的数量为 `0`。**')
A('')
A('| 项 | 现状 |')
A('| --- | --- |')
A('| 权重证据 | **34/34 条**均为「来自库内 benchmark 文字中的百分比」 |')
A('| `evidence_source` | **15/15** 只基金均为 `platform` |')
A('| 权重有效期 | **34/34 条** `weight_effective_from` 为 `NULL` |')
A('| 指数收益口径 | **10/10 个** `return_basis` 为 `unknown` |')
A('| TR 指数准入 | **12/12 个** `formal_series_admitted = 0` |')
A('| 官方映射文档 | **0/12 个** |')
A('| 无指数代码成分 | **6 条** |')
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
    A('| %d | %s | %s | %s | %.2f%% | **否** | %s |' % (
        i, fcode(c['benchmark_name']),
        (c['benchmark_name'] or '')[7:], desc, tot * 100, note))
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
        A('| %s | %s%s | `%s` | %s | %.0f%% |' % (
            x['component_label'] or '-',
            KIND_CN.get(x['semantic_component_kind'],
                        x['semantic_component_kind']), mark,
            x['db_component_type'],
            x['index_code'] or '**无**',
            (x['weight'] or 0) * 100))
    A('')
    tot_sem = F['stats']['weight_sum_excluding_addon'].get(str(cid), 0)
    tot_db = F['stats']['weight_sum_asis_db'].get(str(cid), 0)
    A('**权重合计**：原样 %.2f%% → 剔除加项后 **%.2f%%**' % (
        tot_db * 100, tot_sem * 100))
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
A('## 七、001938 版本分别列示')
A('')
V = F['benchmark_versions_001938']
A('| 项 | 旧版（历史） | 现行版（2026-11-30 起） |')
A('| --- | --- | --- |')
v0, v1 = V['versions'][0], V['versions'][1]
A('| 完整公式 | %s | %s |' % (v0['formula'], v1['formula']))
A('| 股票成分 | %s（`%s`） | %s（`%s`） |' % (
    v0['equity_component'], v0['equity_index_code'],
    v1['equity_component'], v1['equity_index_code']))
A('| 债券成分 | %s（代码 %s） | %s（代码 %s） |' % (
    v0['bond_component'], v0['bond_index_code'] or '**unknown**',
    v1['bond_component'], v1['bond_index_code'] or '**unknown**'))
A('| 权重 | 90% / 10%（platform） | 90% / 10%（**公告未给出完整权重**） |')
A('| 生效日期 | `%s` | **`%s`** |' % (
    v0['effective_from'] or 'unknown', v1['effective_from']))
A('| 结束日期 | `null` | `null`（现行） |')
A('| 公告披露日 | — | `%s` |' % v1['announcement_date'])
A('| 证据等级 | `%s` | **`%s`** |' % (v0['evidence_level'],
                                     v1['evidence_level']))
A('')
A('**公告原文关键句**：')
A('')
A('> %s' % v1['evidence_files'][0]['quote'])
A('')
A('**公告页码**：第 %s 页（%s）' % (
    v1['evidence_files'][0]['page'],
    v1['evidence_files'][0]['page_locator_status']))
A('')
A('**文件 SHA256 校验**：')
A('')
A('| 项 | 值 |')
A('| --- | --- |')
A('| 文件 | `%s` |' % (v1['evidence_files'][0]['file'] or '').split('/')[-1])
A('| 声明 SHA256 | `%s` |' % v1['evidence_files'][0]['sha256_declared'])
A('| 实算 SHA256 | `%s` |' % v1['evidence_files'][0]['sha256_actual'])
A('| 是否一致 | **%s** |' % ('是' if v1['evidence_files'][0]['sha256_match']
                            else '否'))
A('| 字节数 | %s |' % v1['evidence_files'][0]['bytes'])
A('')
A('**库内与官方的关系**：')
A('')
A('> %s' % V['conflict_note'])
A('')
A('**仍未解决**：')
A('')
for x in V['unresolved']:
    A('- %s' % x)
A('')
A('## 八、结论')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 可完整复现基金数 | **0 / 15** |')
A('| 缺少官方权重证据 | 15 / 15 |')
A('| 缺少权重有效期 | 15 / 15 |')
A('| 缺少指数收益口径 | 15 / 15 |')
A('| 成分总数（不变） | **34** |')
A('| 股票指数成分（语义） | **17**（原报 18） |')
A('| 债券指数成分（语义） | **6**（原报 5） |')
A('| 权重异常（A 类登记错误） | **0** |')
A('| 权重异常（B 类特殊结构） | **1**（000051） |')
A('')
A('> **纠错不改变「0/15 可复现」的结论**，但改变了三处事实的定性。')
A('> 缺口的严重程度没有减轻，反而更清楚了：')
A('> 000051 的问题是原文没写满，519066 的问题是库内类型标记错误，')
A('> 001938 的问题是数据库滞后于公告。')
A('')
(OUT / 'phase3B8_0_master_audit.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('master_audit 已重新生成')
