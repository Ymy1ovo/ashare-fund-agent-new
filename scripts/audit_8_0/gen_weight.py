"""生成 phase3B8_0_weight_evidence_audit.md（3B-8.0.1 修订版）"""
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))
HEAD = '3636956a917690d19038c420225848a14d5847d5'

comps = F['composites']
sem = F['components_semantic']
S = F['stats']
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
A('**修订版本**：3B-8.0.1')
A('')
A('---')
A('')
A('## 〇、本版两处修正')
A('')
A('### 修正 1：000051 的 1%% 不是权重')
A('')
A('| 项 | 上一版 | 本版 |')
A('| --- | --- | --- |')
A('| 1% 的记录方式 | 作为 `fixed_rate` **权重成分**参与合计 | 标记为**固定年收益率加项**，`is_weight=False`，不参与权重合计 |')
A('| 权重合计 | **96%**（判为异常） | **95%**（剔除加项后）；异常性质改为「公式结构特殊」 |')
A('')
A('这 1%% 必须从权重口径里剥离，否则会把「原文没写满」误判成「权重登记错误」。')
A('')
A('### 修正 2：000012 是债券指数')
A('')
A('519066 的上证国债指数（`000012`）在数据库里记为 `component_type=index`，'
  '但审计语义应为**债券指数**。本版在分类统计中按债券指数计，'
  '同时保留数据库原值供对照。')
A('')
A('## 一、核心结论')
A('')
A('> **34 条成分中，拥有官方原文权重证据的为 `0` 条。**')
A('')
A('| 检查项 | 通过 | 不通过 | 覆盖率 |')
A('| --- | ---: | ---: | ---: |')
A('| 权重数值已记录 | 34 | 0 | 100% |')
A('| 权重有官方原文 | **0** | **34** | **0%** |')
A('| 证据来自合同/招募书/公告 | **0** | **34** | **0%** |')
A('| 有原始文件 | **0** | **34** | **0%** |')
A('| 原始文件 SHA256 可验证 | **0** | **34** | **0%** |')
A('| 能定位具体页码 | **0** | **34** | **0%** |')
A('| 适用起始日明确 | **0** | **34** | **0%** |')
A('| 适用结束日明确 | **0** | **34** | **0%** |')
A('')
A('**两类「34」不可混淆**：')
A('')
A('| 名称 | 数量 | 内容 | 是否权重证据 |')
A('| --- | ---: | --- | --- |')
A('| `benchmark_composite_component` 记录 | 34 | 成分与权重 | 权重**数值**有，**证据**无 |')
A('| `tr_evidence_files` 记录 | 34 | 中证指数各类文件 | **否**，是指数证据 |')
A('')
A('## 二、34 条成分逐条核查')
A('')
A('| # | 基金 | 成分 | 审计语义类型 | 数据库类型 | 指数代码 | 权重 | 权重证据 | 结论 |')
A('| ---: | --- | --- | --- | --- | --- | ---: | --- | --- |')
for i, c in enumerate(sem, 1):
    code = cid2fund.get(c['composite_id'], '?')
    mark = ' **(重分类)**' if c['semantic_differs_from_db'] else ''
    is_addon = (c['composite_id'] == 16
                and c['component_type'] == 'fixed_rate')
    w = '**加项 1%**' if is_addon else '%.0f%%' % ((c['weight'] or 0) * 100)
    A('| %d | %s | %s | %s%s | `%s` | %s | %s | 解析说明 | **无效** |' % (
        i, code, c['component_label'] or '-',
        KIND_CN.get(c['semantic_component_kind'],
                    c['semantic_component_kind']), mark,
        c['db_component_type'],
        c['index_code'] or '无', w))
A('')
A('## 三、000051 的权重结构专门说明')
A('')
addon = S['fixed_yield_addons'][0]
A('| 项 | 值 |')
A('| --- | --- |')
A('| 原文 | `%s` |' % addon['raw_text'])
A('| 1%% 的语义 | **%s**（`%s`） |' % (addon['addon_semantics_cn'],
                                    addon['addon_semantics']))
A('| 是否权重 | **否**（`is_weight=False`） |')
A('| 数据库登记 | component_id=`%s`，weight=`%s`（**登记为权重，属建模错误**） |'
  % (addon['db_component_id'], addon['db_weight_recorded']))
A('| 期间折算规则 | **`unknown`** |')
A('')
A('**折算规则为何仍未知**：')
A('')
A('> %s' % addon['period_conversion_note'])
A('')
A('**禁止事项**：')
A('')
for x in addon['must_not']:
    A('- %s' % x)
A('')
A('## 四、为什么「解析出 90%」不等于「有官方权重证据」')
A('')
A('| 层面 | 内容 | 是否构成证据 |')
A('| --- | --- | --- |')
A('| 解析结果 | 从 `fund_master.benchmark` 正则出 `0.90` | **否** |')
A('| 文本来源 | 该文本来自第三方接口（`evidence_source=platform`） | **否** |')
A('| 官方原文 | 合同某页写着「中证800指数收益率×90%」 | **是** |')
A('')
A('当前 34 条全部停留在第 1 层。')
A('')
A('## 五、权重合计核对（修正后）')
A('')
A('| 基金 | 原样合计 | 剔除加项后 | 分类 |')
A('| --- | ---: | ---: | --- |')
for cid in sorted(F['stats']['weight_sum_asis_db']):
    asis = F['stats']['weight_sum_asis_db'][cid]
    corr = F['stats']['weight_sum_excluding_addon'][cid]
    if abs(asis - 1.0) <= 1e-4:
        continue
    cls = '—'
    for x in S['weight_anomaly_classification']:
        if x['composite_id'] == int(cid):
            cls = x['class']
    A('| %s | %.2f%% | %.2f%% | `%s` |' % (
        cid2fund.get(int(cid), '?'), asis * 100, corr * 100, cls))
A('')
A('其余 14 只基金：剔除加项后均为 **100.00%**。')
A('')
A('## 六、缺口清单')
A('')
A('| 缺口 | 影响成分数 | 补齐方式 |')
A('| --- | ---: | --- |')
A('| 无官方权重原文 | 34 | 逐只下载合同/招募说明书，定位权重条款页 |')
A('| 无原始文件 SHA256 | 34 | 归档 PDF 并登记 SHA256 与页码 |')
A('| 无权重适用起始日 | 34 | 从合同/公告确定版本生效日 |')
A('| 无权重适用结束日 | 34 | 需下版公告或合同修订证明 |')
A('| 固定收益率加项折算规则未知 | 1 | 查合同中对「按期间折算」的说明 |')
A('| 000051 剩余 5% 去向未交代 | 1 | 复查原文是否有遗漏表述 |')
A('')
A('## 七、结论')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 官方权重证据覆盖率 | **0 / 34 = 0%** |')
A('| 有效日期覆盖率 | **0 / 34 = 0%** |')
A('| 可用于正式计算 | **0 条** |')
A('| 权重合计异常（原样口径） | 1 只（000051，96%） |')
A('| 权重合计异常（剔除加项后） | 1 只（000051，95%） |')
A('| 性质 | **公式结构特殊，非登记错误** |')
A('')
(OUT / 'phase3B8_0_weight_evidence_audit.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('weight_evidence_audit 已重新生成')
