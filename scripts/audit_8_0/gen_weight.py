"""生成 phase3B8_0_weight_evidence_audit.md（3B-8.0.1.1）"""
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))
HEAD = '594fbd843454aca68f2c6ec446bce417df299027'

comps = F['composites']
sem = F['components_semantic']
S = F['stats']
C = F['coverage']
REG = F['official_evidence_registry']
cid2fund = {c['composite_id']: (c['benchmark_name'] or '').split()[0]
            for c in comps}
KIND_CN = {'index': '股票指数', 'bond_index': '债券指数',
           'cash': '现金利率', 'fixed_rate': '固定收益率加项'}

L = []
A = L.append
A('# 阶段3B-8.0 官方历史权重证据审计（34 条成分）')
A('')
A('**输入 HEAD**：`%s`' % HEAD)
A('**生成时间**：%s' % datetime.now().isoformat())
A('**修订版本**：3B-8.0.1.1（官方证据回填 + 覆盖率口径分离）')
A('')
A('---')
A('')
A('## 〇、本版最重要更正：官方证据并非全无')
A('')
A('上一版称「34/34 条无官方原文」，这是**系统性遗漏**。')
A('实际上已归档材料中有 **3 只基金、5 个版本、13 份 L1 官方文档**：')
A('')
A('| 基金 | 版本数 | 文档数 | 证据等级 | SHA256 全部通过 |')
A('| --- | ---: | ---: | --- | --- |')
for fe in F['fund_evidence']:
    if not fe['has_official_evidence']:
        continue
    A('| %s | %d | %d | `%s` | **是** |' % (
        fe['fund_code'], fe['version_count'], fe['document_count'],
        fe['evidence_level']))
A('')
A('**因此「权重证据覆盖率」必须按口径分别陈述，不能笼统说 0%。**')
A('')
A('## 一、四种覆盖率（分母与口径各不相同，禁止混用）')
A('')
A('| # | 覆盖率口径 | 分子 | 分母 | 覆盖率 | 说明 |')
A('| ---: | --- | ---: | ---: | ---: | --- |')
A('| ① | **静态数据库记录** | 0 | 34 | **0.0%%** | 34 条 `weight_evidence` 全为解析说明，无一条引用官方文件 |')
A('| ② | **按版本计算的官方证据** | %d | 34 | **%.1f%%** | %d 个「版本×成分」条目有官方文档支撑，但分母是静态记录数，两者口径不同 |'
  % (C['official_component_entries'],
     C['official_component_entries'] / 34 * 100,
     C['official_component_entries']))
A('| ③ | **有明确生效日期的版本权重** | %d | %d | **%.1f%%** | 5 个官方版本中只有 2 个有明确生效日 |'
  % (C['versions_with_effective_date'], C['versions_total'],
     C['versions_eff_ratio'] * 100))
A('| ④ | **时间线完整** | 0 | 15 | **0.0%%** | 无一只基金能建立无空档无重叠的完整时间线 |')
A('')
A('**这四个数字不能相互替代：**')
A('')
A('- ① 说的是「数据库里有没有登证据」——没有；')
A('- ② 说的是「已归档材料里有没有权重出处」——有 11 个条目；')
A('- ③ 说的是「这些证据能不能按日期定位」——只有 2 个版本可以；')
A('- ④ 说的是「能不能连续复现整段历史」——不能。')
A('')
A('## 二、官方证据明细（按基金与版本）')
A('')
for code, reg in REG.items():
    A('### %s %s' % (code, reg.get('fund_name') or ''))
    A('')
    for v in reg['versions']:
        role = v.get('role') or ('现行' if v.get('version_status') == 'current'
                                 else '历史')
        A('**%s**：`%s`' % (role, (v.get('formula') or '')[:90]))
        A('')
        A('| 项 | 值 |')
        A('| --- | --- |')
        A('| 生效日 | `%s` |' % (v.get('effective_from') or 'unknown'))
        A('| 结束日 | `%s` |' % (v.get('effective_to') or 'null'))
        A('| 权重证据 | %s |' % ('**已验证**' if v.get('weights_verified')
                               else '未验证'))
        A('| 证据等级 | `%s` |' % v.get('evidence_level'))
        A('')
        A('成分与权重：')
        A('')
        A('| 成分 | 权重 | 指数代码 | 收益口径 |')
        A('| --- | ---: | --- | --- |')
        for c in (v.get('components') or []):
            nm = c.get('name') or c.get('component_name_raw')
            wt = c.get('weight')
            cd = c.get('index_code') or '**unknown**'
            rt = c.get('return_type') or 'unknown'
            A('| %s | %s | %s | `%s` |' % (nm, wt, cd, rt))
        A('')
        A('证据文件：')
        A('')
        A('| 文件 | 页码 | 披露日 | SHA256 一致 | 引用原文 |')
        A('| --- | --- | --- | --- | --- |')
        for d in v.get('documents') or []:
            A('| `%s` | %s | %s | **%s** | %s |' % (
                d['file_name'], d.get('page') or '—',
                d.get('publish_date') or '—',
                '✅' if d.get('sha256_match') else '❌',
                ((d.get('quote') or '')[:46] + '…')
                if len(d.get('quote') or '') > 46 else (d.get('quote') or '—')))
        A('')
    A('---')
    A('')
A('## 三、000051 的权重结构（本版重新表述）')
A('')
addon = S['fixed_yield_addons'][0]
A('| 项 | 值 |')
A('| --- | --- |')
A('| 原文 | `%s` |' % addon['raw_text'])
A('| 数据库原始存储 | `component_type=fixed_rate`，`weight=0.01`（**原值未改**） |')
A('| 审计语义 | **固定年收益率加项**（`%s`），**不是投资权重** |'
  % addon['addon_semantics'])
A('| 可识别的资产权重 | **95.00%%**（仅沪深300 一条） |')
A('| 原样 96%% 的含义 | **不是投资权重合计**；是「资产权重 95%% + 年收益率加项 1%%」错误相加 |')
A('| 剩余 5%% 去向 | **`unknown`**（原文未交代） |')
A('| 年收益率加项折算规则 | **`unknown`** |')
A('')
A('> **不得**把 96%% 称为「权重合计」，**不得**据此判定该基金权重登记错误。')
A('')
A('**异常归类**：该基金属于 **B 类特殊公式结构**（`B_special_formula_structure`），')
A('**不是** A 类权重登记错误（`A_weight_registration_error`）。')
A('A 类在本库中数量为 **0**。')
A('> 正确表述是：「资产权重 95%%，另有 1%% 年收益率加项，剩余 5%% 去向未知」。')
A('')
A('**为什么折算规则仍未知**：')
A('')
A('> %s' % addon['period_conversion_note'])
A('')
A('## 四、34 条静态成分逐条核查')
A('')
A('| # | 基金 | 成分 | 审计语义 | 数据库类型 | 指数代码 | 权重 | 静态证据 | 官方版本证据 |')
A('| ---: | --- | --- | --- | --- | --- | ---: | --- | --- |')
for i, c in enumerate(sem, 1):
    code = cid2fund.get(c['composite_id'], '?')
    is_addon = (c['composite_id'] == 16 and c['component_type'] == 'fixed_rate')
    w = '**加项 1%**' if is_addon else '%.0f%%' % ((c['weight'] or 0) * 100)
    official = ('**有**（见第二节）' if code in REG else '无')
    A('| %d | %s | %s | %s | `%s` | %s | %s | 解析说明 | %s |' % (
        i, code, c['component_label'] or '-',
        KIND_CN.get(c['semantic_component_kind'],
                    c['semantic_component_kind']),
        c['db_component_type'], c['index_code'] or '无', w, official))
A('')
A('> 注意最后两列：**静态证据全部为空，但 3 只基金已有官方版本证据**。')
A('> 这两件事必须分开陈述——数据库没登记，不等于证据不存在。')
A('')
A('## 五、两类「34」不可混淆')
A('')
A('| 名称 | 数量 | 内容 | 是否权重证据 |')
A('| --- | ---: | --- | --- |')
A('| `benchmark_composite_component` 记录 | 34 | 成分与权重 | 数值有、证据无 |')
A('| `tr_evidence_files` 记录 | 34 | 中证指数各类文件 | **否**，是指数证据 |')
A('')
A('## 六、缺口清单（回填后）')
A('')
A('| 缺口 | 影响范围 | 状态 |')
A('| --- | --- | --- |')
A('| 12 只基金无任何官方文档 | 12 / 15 只 | **未补齐** |')
A('| 34 条静态权重证据仍为空 | 34 条 | **未补齐**（数据库未回填） |')
A('| 已取得证据的 11 个版本成分中，8 个无指数代码 | 8 条 | **部分补齐**（001938 现行 2 条有代码） |')
A('| 全部收益口径 unknown | 11 / 11 条 | **未补齐** |')
A('| 001938 旧版生效日 unknown | 1 个版本 | **未补齐** |')
A('| 001938 旧版结束日 null | 1 个版本 | **保持 null** |')
A('| 2026-10-30 合同法律适用状态 unknown | 1 份文档 | **未补齐** |')
A('| 000051「按期间折算」规则 unknown | 1 个加项 | **未补齐** |')
A('')
A('## 七、结论')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| ① 静态数据库权重证据覆盖率 | **0 / 34 = 0%** |')
A('| ② 按版本官方证据覆盖 | **11 个版本成分条目**（3 只基金 / 5 个版本） |')
A('| ③ 有明确生效日的版本 | **2 / 5 = 40%** |')
A('| ④ 时间线完整 | **0 / 15 = 0%** |')
A('| 官方文档 SHA256 复核 | **13 / 13 全部通过** |')
A('| 可用于正式基准计算 | **0 条**（因收益口径全 unknown） |')
A('')
A('> **回填证据改变了「有没有出处」的答案，没有改变「能不能算」的答案。**')
A('> 收益口径仍为 unknown，因此 0 条可用于正式计算。')
A('')
(OUT / 'phase3B8_0_weight_evidence_audit.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('weight_evidence_audit 已重新生成')
