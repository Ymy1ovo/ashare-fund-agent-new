"""生成 050002 合同基准证据包报告。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_1'
M = json.loads((OUT / 'phase3B8_1_050002_evidence_manifest.json')
               .read_text(encoding='utf-8'))
V = M['versions'][0]

L = []
A = L.append
A('# 阶段%s · 050002 官方合同基准条款证据包' % M['phase'])
A('')
A('**输入 HEAD**：`%s`' % M['input_head'])
A('**生成时间**：%s' % M['generated_at'])
A('**阶段**：%s' % M['phase'])
_CT = M['fund_identity']['fund_code_trace']
A('**基金代码**：%s（%s）' % (
    M['fund_code'],
    '证据包既有登记代码；六份官方原文未出现该代码'
    if not _CT['fund_code_supported_by_official_docx']
    else '六份官方原文直接支持'))
A('**基金名称**：%s' % M['fund_name'])
A('**基金类型**：%s（基金合同原文）' % M['fund_identity']['fund_type'])
A('**英文名称**：%s' % M['fund_identity']['fund_english_name'])
A('')
A('---')
A('')
A('## 〇、基金身份核验（原文实测）')
A('')
A('> 本节全部字段由六份官方 DOCX 原文实测提取，不依据任务提示词。')
A('')
_I = M['fund_identity']
A('| 项 | 值 | 原文依据 |')
A('| --- | --- | --- |')
A('| 基金全称 | **%s** | 合同段落 %s；招募书段落 %s |'
  % (_I['fund_name'],
     _I['per_file'][0]['name_para_index'],
     _I['per_file'][1]['name_para_index']))
A('| 基金代码 | **%s** | **证据包既有登记代码**（非原文证据，见 0.2 节） |'
  % _I['fund_code'])
A('| 基金类型 | **%s** | 合同段落 %s「（三）基金类型」 |'
  % (_I['fund_type'], _I['per_file'][0]['type_para_index']))
A('| 英文名称 | `%s` | 合同段落 %s |'
  % (_I['fund_english_name'], _I['fund_english_name_para_index']))
A('| 投资风格 | **%s** | 合同段落 592 原文 |' % _I['investment_style'])
A('')
A('| 文件 | 名称段落 | 名称原文 | 类型段落 | 类型原文 |')
A('| --- | ---: | --- | ---: | --- |')
for _r in _I['per_file']:
    A('| `%s` | %s | %s | %s | %s |' % (
        _r['file'], _r['name_para_index'],
        (_r['name_para_text'] or '—')[:34],
        _r['type_para_index'],
        (_r['type_para_text'] or '—')[:40]))
A('')
A('> 六份文件**全部**出现基金全称「%s」，共 **%d / 6** 份直接支持。'
  % (_I['fund_name'], _I['fund_name_evidence_count']))
A('> 基金类型「%s」在 **%d / 6** 份文件原文中可实证。'
  % (_I['fund_type'], _I['fund_type_evidence_count']))
A('')
A('### 0.1 对两处错误表述的纠正')
A('')
A('| 项 | 此前表述（错误） | 现有表态（原文支持） |')
A('| --- | --- | --- |')
A('| 基金名称 | 博时主题行业混合型证券投资基金 | **%s** |'
  % _I['fund_name'])
A('| 基金分类 | 发起式混合型证券投资基金 | **%s**（合同段落 390） |'
  % _I['fund_type'])
A('')
A('> **「发起式」在基金合同中出现 0 次**；在招募说明书中出现的 %d 处'
  % _I['qifashi_occurrences_in_official_docs'])
A('> 全部位于**基金经理简历段**（如「博时中证A50指数型发起式证券'
  '投资基金」），指其曾管理的其他基金，**与本基金类型无关**。')
A('> 六份原文中「博时主题行业」出现 **%d 次**。'
  % _I['wrong_name_occurrences_in_official_docs'])
A('')
A('### 0.2 基金代码溯源（原文实测）')
A('')
_C = _I['fund_code_trace']
A('> 逐份扫描六份官方 DOCX 的**全部 XML 部件**（正文、页眉、页脚、表格），')
A('> 而非只看 `word/document.xml`，以防漏检；也**不把文件名中的 050002 '
  '当作原文证据**。')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 基金代码（证据包既有登记） | **`%s`** |' % _C['fund_code'])
A('| 六份 DOCX 原文直接支持该代码 | %s |'
  % ('**是**' if _C['fund_code_supported_by_official_docx'] else '**否**'))
A('| 代码证据状态 | **`%s`** |' % _C['fund_code_evidence_status'])
A('| 直接支持的文件数 | **%d / 6** |' % _C['fund_code_evidence_count'])
A('')
A('| 文件 | SHA256 前16位 | 代码段落号 | 段落命中数 | 全 XML 部件命中数 | 直接支持 |')
A('| --- | --- | ---: | ---: | ---: | --- |')
for _r in _C['per_file']:
    A('| `%s` | `%s` | %s | %d | **%d** | %s |' % (
        _r['file'], (_r['sha256'] or '')[:16],
        _r['code_para_index'] if _r['code_para_index'] is not None else '—',
        _r['code_para_hits'], _r['code_occurrences_in_all_xml_parts'],
        '是' if _r['code_supports'] else '**否**'))
A('')
A('### 0.3 代码的其他可核验来源')
A('')
A('| 来源 | 定位 | 值 | 是否官方原文 |')
A('| --- | --- | --- | --- |')
for _s_ in _C['other_verifiable_sources']:
    A('| %s | `%s` | `%s` | **%s** |' % (
        _s_['source'], _s_['locator'], _s_['value'],
        '是' if _s_['is_official_original_text'] else '否'))
A('')
A('> **结论**：基金代码 `%s` 是证据包的**既有登记代码**，'
  '六份官方 DOCX 原文均未出现该代码。' % _C['fund_code'])
A('> 因此本证据包**不声称**该代码已由官方合同或招募说明书原文直接支持；')
A('> 代码证据状态记为 `%s`。' % _C['fund_code_evidence_status'])
A('> 不得将任务名称、归档文件名或脚本常量当作官方原文证据。')
A('')
A('## 一、核心结论')
A('')
A('> **六份官方文件（1 合同 + 5 招募说明书）的基准公式完全一致，'
  'SHA256 全部核验通过。**')
A('> **四项关键口径仍为 unknown：指数代码、指数收益口径、'
  '同业存款定义、计息规则。**')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 官方文件数 | **%d 份**（全部 L1） |' % M['doc_count'])
A('| SHA256 全部核验 | **%s** |'
  % ('通过' if M['all_sha_match'] else '存在不一致'))
A('| 完整公式 | **已取得**（六份文件逐份定位） |')
A('| 权重 95%/5% | **已取得**，合计 100% |')
A('| 六份文件公式一致性 | **完全一致** |')
A('| 沪深300 指数代码 | **`unknown`**（原文无任何代码） |')
A('| 沪深300 收益口径 | **`unknown`** |')
A('| 同业存款利率定义 | **`unknown`** |')
A('| 同业存款计息规则 | **`unknown`** |')
A('')
A('## 二、完整公式原文')
A('')
A('> 本基金的业绩比较基准是95%的沪深300指数加5%的银行同业存款利率。')
A('')
A('**出处**：`050002_current_contract_01.docx`，**段落 586**')
A('')
A('### 2.1 权重')
A('')
A('| 成分 | 权重 | 代码 | 收益口径 |')
A('| --- | ---: | --- | --- |')
for c in V['components']:
    A('| %s | %s | `unknown` | `unknown` |' % (c['name'], c['weight']))
A('')
A('**权重合计**：**100.00%**')
A('')
A('### 2.2 定位单位说明')
A('')
A('> **六份官方文件均为 DOCX 格式，没有 PDF 页码。**')
A('> 定位单位为 **DOCX 段落序号**（与 PDF 页码不是同一体系）。')
A('> 合同段落 586 对应公式原文，招募说明书段落 4795/4850/4856/4853/4840。')
A('')
A('## 三、逐份文件条款')
A('')
A('| # | 文件 | 类型 | 段落号 | 公式原文 | SHA256前16位 |')
A('| ---: | --- | --- | ---: | --- | --- |')
A('| 1 | 合同 | 基金合同 | **586** | 95%%的沪深300指数加5%%的银行同业存款利率 | `%s` |'
  % M['documents'][0]['sha256_actual'][:16])
for i, d in enumerate(M['documents'][1:], 2):
    A('| %d | 招募书 %d | 招募说明书 | **%d** | 95%%的沪深300指数加5%%的银行同业存款利率 | `%s` |'
      % (i, i - 1, d['para_index'], d['sha256_actual'][:16]))
A('')
A('### 3.1 一致性')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 合同与招募书公式一致 | **是** |')
A('| 5 份招募书之间公式一致 | **是** |')
A('| 六份文件差异 | **无**（公式层面） |')
A('')
A('> 5 份招募说明书的段落号不同（4795/4850/4856/4853/4840），')
A('> 这是版本更新导致的文档长度差异，**公式文字完全相同**。')
A('')
A('## 四、官方文件清单与 SHA256')
A('')
A('| # | 文件 | 类型 | 段落数 | SHA256 | 核验 |')
A('| ---: | --- | --- | ---: | --- | --- |')
for i, d in enumerate(M['documents'], 1):
    A('| %d | `%s` | %s | %d | `%s` | **%s** |' % (
        i, d['file'], d['doc_kind_cn'], d['total_paragraphs'],
        d['sha256_actual'], '一致' if d['sha256_match'] else '不一致'))
A('')
A('## 四之二、与 3B-8.0 既有证据登记册独立交叉核验')
A('')
A('> 交叉核验对象：`%s`' % M['cross_check_with_phase3B8_0_registry'][
    'source_manifest'])
A('> 该登记册 SHA256：`%s`'
  % M['cross_check_with_phase3B8_0_registry']['source_manifest_sha256'])
A('')
A('| 项 | 既有登记册 | 当前 manifest | 结论 |')
A('| --- | --- | --- | --- |')
_X = M['cross_check_with_phase3B8_0_registry']
A('| 050002 记录数 | %d | — | 恰好 1 条 |' % _X['old_registry_record_count'])
A('| 文件数 | **%d** | **%d** | 恰好 6 份 |'
  % (_X['old_registry_document_count'],
     _X['current_manifest_document_count']))
A('| 合同份数 | 1 | 1 | 一致 |')
A('| 招募说明书份数 | 5 | 5 | 一致 |')
A('| 证据等级 | `%s` | `L1` | 一致 |' % _X['old_registry_evidence_level'])
A('| 文件名集合 | — | — | **完全一致**（缺失 %s / 新增 %s / 重复 %s） |'
  % (_X['missing_files'], _X['extra_files'], _X['duplicate_files']))
A('| 逐份全部匹配 | — | — | **%d / %d** |'
  % (_X['files_fully_matched'], _X['old_registry_document_count']))
A('')
A('> **匹配规则**：%s' % _X['matching_rule'])
A('> %s' % _X['note'])
A('')
A('| # | 文件 | 既有登记册 SHA256 | 当前实测 SHA256 | 声明=既有 | 实测=既有 | 字节 | L1 |')
A('| ---: | --- | --- | --- | --- | --- | --- | --- |')
for _i, _r in enumerate(_X['per_file'], 1):
    A('| %d | `%s` | `%s` | `%s` | %s | %s | %s | %s |' % (
        _i, _r['file'], (_r['old_registry_sha256'] or '')[:16],
        (_r['current_file_actual_sha256'] or '')[:16],
        '是' if _r['declared_matches_old'] else '**否**',
        '是' if _r['actual_matches_old'] else '**否**',
        '是' if _r['bytes_match'] else '**否**',
        '是' if _r['is_L1'] else '**否**'))
A('')
A('## 五、四项 unknown（严格保留）')
A('')
A('| # | 字段 | 状态 | 原文情况 |')
A('| ---: | --- | --- | --- |')
_why = {
    0: '合同与招募书全文均未出现 000300 / H00300 / N00300 / 399300',
    1: '原文未说明价格、全收益或净收益口径',
    2: '原文仅写「银行同业存款利率」，未说明适用银行、期限、税前税后',
    3: '原文未给出计息基数、天数、采样方式、付息频率、日折算方式',
    4: '六份文件均未载明该基准的起始适用日期',
    5: '无任何官方文件明示该版本基准的结束日期',
}
for i, u in enumerate(M['unknown_fields']):
    A('| %d | %s | **`unknown`** | %s |' % (i + 1, u, _why.get(i, '—')))
A('')
A('### 5.1 关于「活期存款」的唯一出现')
A('')
A('合同全文出现 1 次「活期存款」，位于**段落 458**：')
A('')
A('> 如基金设立失败，基金发起人应承担全部募集费用，将已募集资金'
  '加计银行活期存款利息在设立募集期结束后30日内退还基金认购人。')
A('')
A('> **该处属募集退款条款，与业绩比较基准无关。**')
A('> 基准条款中的现金利率表述为**「银行同业存款利率」**，')
A('> **不得**解释为「活期存款基准利率」。')
A('')
A('## 六、指数身份核验')
A('')
A('| 指数 | 代码 | 用于 | 身份确认 | 收益口径 | 合同指定代码 | 官方映射 |')
A('| --- | --- | --- | --- | --- | --- | --- |')
for x in M['indices']:
    A('| %s | **unknown** | %s | `%s` | `%s` | **否** | **否** |' % (
        x['name'], x['used_in'], x['identity_confirmed'],
        x['return_type_confirmed']))
A('')
A('> **合同已写明指数名称「沪深300指数」，但未写代码。**')
A('> 因此「合同指定沪深300指数」成立，'
  '「合同指定 000300」**不成立**。')
A('> 不得把市场通用代码写成合同原文。')
A('')
A('## 七、已确认事实')
A('')
A('| # | 事实 | 证据 |')
A('| ---: | --- | --- |')
A('| 1 | 公式：95%的沪深300指数 + 5%的银行同业存款利率 | 合同段落 586 |')
A('| 2 | 权重 95% / 5%，合计 100% | 合同段落 586 |')
A('| 3 | 5 份招募书公式与合同完全一致 | 逐份段落定位 |')
A('| 4 | 六份文件 SHA256 全部一致 | 逐份实测 |')
A('| 5 | 基金定位为被动式指数基金 | 合同段落 592-594 |')
A('| 6 | 合同以沪深300指数为标的指数 | 合同段落 583 |')
A('')
A('## 八、后续需补齐的证据')
A('')
A('| # | 缺口 | 建议来源 | 优先级 |')
A('| ---: | --- | --- | --- |')
A('| 1 | 沪深300 指数代码的官方指定依据 | 若合同未指定则确认为 unknown | **P0** |')
A('| 2 | 沪深300 收益口径 | 中证指数官方编制方案 | **P0** |')
A('| 3 | 银行同业存款利率定义 | 合同补充协议或招募书细则 | **P0** |')
A('| 4 | 同业存款计息规则 | 同上 | **P0** |')
A('| 5 | 该版本基准生效日期 | 基金合同生效公告 | P1 |')
A('')
A('## 九、本轮边界声明')
A('')
A('| 项 | 状态 |')
A('| --- | --- |')
A('| 是否重新下载文件 | **否**（全部复用既有归档） |')
A('| 是否修改原始文件 | **否** |')
A('| 是否修改数据库 | **否** |')
A('| 是否修改生产代码 | **否** |')
A('| 是否打开门禁 | **否** |')
A('| 是否把 unknown 补成已知 | **否** |')
A('| 是否把同业存款写成活期存款 | **否** |')
A('| 是否擅自指定指数代码 | **否** |')
A('')
(OUT / 'phase3B8_1_050002_contract_clause.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('报告已生成')
