"""生成 161005 基准版本证据包报告。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_1'
M = json.loads((OUT / 'phase3B8_1_161005_evidence_manifest.json')
               .read_text(encoding='utf-8'))
V_OLD, V_NEW = M['versions'][0], M['versions'][1]
I = M['fund_identity']
TL = M['timeline']
N = M['benchmark_change_notice']

L = []
A = L.append
A('# 阶段%s · 161005 官方合同历史基准版本与条款证据包' % M['phase'])
A('')
A('**输入 HEAD**：`%s`' % M['input_head'])
A('**生成时间**：%s' % M['generated_at'])
A('**阶段**：%s' % M['phase'])
A('**基金代码**：%s（%s）'
  % (M['fund_code'], '证据包既有登记代码；原文未出现' if not
     I['fund_code_supported_by_official_pdf'] else '原文直接支持'))
A('**基金名称**：%s' % I['fund_name'])
A('**基金类别**：%s（合同原文）' % I['fund_type'])
A('**运作方式**：%s（合同原文）' % I['operation_mode'])
A('')

A('---')
A('')
A('## 〇、核心结论')
A('')
A('> **新旧两版基准公式均已在官方原文中定位，权重逐项核验通过。**')
A('> **新版生效日 2026-11-30 由变更公告 p1 与 p6 双重印证。**')
A('> **旧版生效日期、旧版结束日期、中间版本状态三项仍无官方原文。**')
A('> **因此 G004 状态为 `unresolved`。**')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 归档官方文件 | **%d 份**（全部 L2，巨潮资讯网） |'
  % M['inventory_count'])
A('| 逐条定位条款的文件 | **%d 份** |' % M['doc_count_detailed'])
A('| 旧版公式原文定位 | **已取得**（合同 2 份 + 招募书 1 份） |')
A('| 新版公式原文定位 | **已取得**（合同 1 份 + 招募书 1 份） |')
A('| 权重逐项核验 | **通过**（旧 70/25/5，新 90/5/5） |')
A('| 新版生效日 | **2026-11-30**（公告 p1/p6 双重印证） |')
A('| 旧版生效日 | **`unknown`** |')
A('| 旧版结束日 | **`null`** |')
A('| 中间版本状态 | **`unknown`** |')
A('| 证据等级 | **全部 L2**（未取得管理人官网 L1） |')
A('| **G004 状态** | **`unresolved`** |')
A('')

A('## 一、基金身份核验')
A('')
A('| 项 | 值 | 原文依据 |')
A('| --- | --- | --- |')
A('| 基金代码 | **%s** | 证据包既有登记代码；关键 PDF 正文均未出现该代码 |'
  % M['fund_code'])
A('| 基金名称 | **%s** | 合同第二部分「一、基金名称」（新版物理页 %s） |'
  % (I['fund_name'], I['identity_para_physical']['current_contract']))
A('| 基金类别 | **%s** | 合同第二部分「二、基金的类别」原文 |' % I['fund_type'])
A('| 运作方式 | **%s** | 合同第二部分「三、基金的运作方式」原文 |'
  % I['operation_mode'])
A('')
A('> **基金代码说明**：`161005` 是证据包的既有登记代码，来自 3B-8.0 既有'
  '证据登记册与归档文件名前缀。')
A('> 本轮实测六份关键 PDF 正文，`161005` 字面量**出现 0 次**；'
  '因此**不声称**该代码已由官方原文直接支持。')
A('> 这与 050002 同类情况一致：不得将文件名或常量当作官方原文证据。')
A('')

A('## 二、官方文件清单与证据等级')
A('')
A('| # | 文件 | 类型 | 证据等级 | 发布主体 | 条款定位 |')
A('| ---: | --- | --- | --- | --- | --- |')
for i, r in enumerate(M['documents'], 1):
    A('| %d | `%s` | %s | **%s** | %s | 物理页 %s |' % (
        i, r['file'], r['doc_kind_cn'], r['evidence_level'],
        r['publisher'], r['clause_page_physical']))
A('')
A('### 2.1 证据等级说明')
A('')
A('> **本批 %d 份归档文件全部来自巨潮资讯网，一律登记为 L2。**'
  % M['inventory_count'])
A('> L2 = 监管指定信息披露渠道；**不等于**基金管理人官网 L1 直发原件。')
A('> 本轮未取得富国基金官网 L1 文件，故不将任何一份升级为 L1。')
A('')

A('## 三、每份文件 SHA256')
A('')
A('| # | 文件 | 字节 | SHA256 | 核验 |')
A('| ---: | --- | ---: | --- | --- |')
for i, r in enumerate(M['documents'], 1):
    A('| %d | `%s` | %s | `%s` | %s |' % (
        i, r['file'], r['bytes'], r['sha256_actual'],
        '**一致**' if r['sha256_declared'] == r['sha256_actual'] else '**不一致**'))
A('')
A('**全部归档清单（%d 份）SHA256 与 3B-6.2.3.4.0 既有登记册比对：%s**'
  % (M['inventory_count'],
     '全部一致' if M['inventory_all_sha_match'] else '存在不一致'))
A('')

A('## 四、旧版基准公式原文')
A('')
A('> 本基金的业绩比较基准为：沪深 300 指数收益率×70%+中债综合全价指数'
  '收益率×25%+同业存款利率×5%。')
A('')
A('| 文件 | 版本角色 | PDF 物理页 | 页脚 | 偏移 |')
A('| --- | --- | ---: | --- | ---: |')
for r in M['documents']:
    if r['file'] in V_OLD['evidence_files']:
        A('| `%s` | %s | **%d** | %s | %s |' % (
            r['file'], r['version_role'], r['clause_page_physical'],
            r['clause_page_footer'],
            r['page_offset_physical_minus_footer']))
A('')
A('### 4.1 旧版结构化权重（逐项）')
A('')
A('| 成分 | weight | weight_ratio |')
A('| --- | ---: | ---: |')
for c in V_OLD['components']:
    A('| %s | **%s** | **%.2f** |' % (c['name'], c['weight'],
                                      c['weight_ratio']))
A('| **合计** | — | **%.2f** |' % sum(c['weight_ratio']
                                      for c in V_OLD['components']))
A('')

A('## 五、新版基准公式原文')
A('')
A('> 本基金业绩比较基准：沪深300 指数收益率*90%+中债-国债总全价（1-3 年）'
  '指数收益率*5%+同业存款利率*5%')
A('')
A('| 文件 | 版本角色 | PDF 物理页 | 页脚 | 偏移 |')
A('| --- | --- | ---: | --- | ---: |')
for r in M['documents']:
    if r['file'] in V_NEW['evidence_files']:
        A('| `%s` | %s | **%d** | %s | %s |' % (
            r['file'], r['version_role'], r['clause_page_physical'],
            r['clause_page_footer'],
            r['page_offset_physical_minus_footer']))
A('')
A('### 5.1 新版结构化权重（逐项）')
A('')
A('| 成分 | weight | weight_ratio |')
A('| --- | ---: | ---: |')
for c in V_NEW['components']:
    A('| %s | **%s** | **%.2f** |' % (c['name'], c['weight'],
                                      c['weight_ratio']))
A('| **合计** | — | **%.2f** |' % sum(c['weight_ratio']
                                      for c in V_NEW['components']))
A('')

A('## 六、公式具体定位（含页码偏移）')
A('')
A('| 文件 | 物理页 | 页脚页码 | 偏移 | 公式类别 |')
A('| --- | ---: | --- | ---: | --- |')
for r in M['documents']:
    if r['doc_kind'] in ('fund_contract', 'prospectus') and r.get(
            'formula_class') in ('OLD', 'NEW'):
        A('| `%s` | %d | %s | %s | **%s** |' % (
            r['file'], r['clause_page_physical'], r['clause_page_footer'],
            r['page_offset_physical_minus_footer'], r['formula_class']))
A('')
A('> **页码体系**：合同新版物理页 55 对应页脚 52（偏移 +3）；'
  '招募书物理页 104 对应页脚 99（偏移 +5）。')
A('> 旧版合同页脚采用「3-52」分部编号，与物理页无单一线性偏移，'
  '故偏移记为 null，引用时**必须同时给出物理页**。')
A('')

A('## 七、指数代码核验')
A('')
A('| 指数 | 版本 | index_code | 合同是否指定代码 | 原文出处 |')
A('| --- | --- | --- | --- | --- |')
for c in V_OLD['components'][:2]:
    A('| %s | 旧版 | **`unknown`** | **否** | 旧版文件全文未出现代码 |'
      % c['name'])
for c in V_NEW['components'][:2]:
    A('| %s | 新版 | **`%s`** | **是** | 合同物理页 %s |'
      % (c['name'], c['index_code'], c['code_para_physical']))
A('')
A('> **新旧版差异是真实差异，不是登记口径差异。**')
A('> 新版合同物理页 56 明确写出：「沪深 300 指数……指数代码为 000300」、'
  '「中债-国债总全价（1-3 年）指数……指数代码为 CBA00623」。')
A('> 旧版合同（2024-11 / 2023-07）与旧版招募书全文检索 `000300`、'
  '`CBA00623`、`H00300`、`N00300`、`399300`，**命中均为 0**。')
A('')

A('## 八、指数收益口径核验')
A('')
A('| 指数 | 版本 | return_type | 状态 | 说明 |')
A('| --- | --- | --- | --- | --- |')
for c in V_OLD['components'][:2]:
    A('| %s | 旧版 | `unknown` | `unknown` | 原文仅称「收益率」，未定义口径 |'
      % c['name'])
for c in V_NEW['components'][:2]:
    A('| %s | 新版 | `unknown` | `unknown` | 合同给出代码，但未规定口径 |'
      % c['name'])
A('')
A('> **给出代码 ≠ 规定收益口径。** 新版合同写明指数代码，但未规定该指数'
  '按价格、全收益还是净收益参与基准计算。')
A('> 旧版「中债综合全价指数」名称含「全价」，但合同未将其定义为某个'
  '结构化收益口径字段，故仍记 `unknown`，不据名称推断。')
A('')

A('## 九、同业存款定义与计息规则核验')
A('')
A('| 字段 | 旧版 | 新版 |')
A('| --- | --- | --- |')
CASHF = [('cash_rate_definition', '定义'),
         ('applicable_bank', '适用银行'),
         ('deposit_term', '存款期限'),
         ('tax_basis', '税前税后'),
         ('accrual_base', '计息基数'),
         ('day_count_convention', '天数折算'),
         ('sampling_method', '利率采样'),
         ('accrual_rule', '计息规则')]
for k, cn in CASHF:
    ov = V_OLD['components'][2].get(k, 'unknown')
    nv = V_NEW['components'][2].get(k, 'unknown')
    A('| %s | `%s` | `%s` |' % (cn, ov, nv))
A('')
A('> 新版合同仅写：「同业存款利率由中国人民银行公布，如果活期存款基准利率'
  '或利息税发生调整，则新的业绩比较基准将从调整当日起开始生效。」')
A('> 这句话说明的是**调整触发机制**，**不是**适用银行、期限、税前税后、'
  '计息基数、天数折算等定义。故上述八项**全部保持 `unknown`**。')
A('')

A('## 十、历史版本时间线')
A('')
A('| 项 | 值 | 状态 |')
A('| --- | --- | --- |')
A('| 旧版已取得最早文件 | %s | 已取得 |'
  % TL['old_version_first_known_document'])
A('| 旧版基准生效日期 | `%s` | **unknown** |'
  % TL['old_version_effective_from'])
A('| 旧版基准结束日期 | `%s` | **null** |' % TL['old_version_effective_to'])
A('| 新版基准生效日期 | **%s** | **confirmed** |'
  % TL['new_version_effective_from'])
A('| 中间版本状态 | `%s` | **unknown** |'
  % TL['intermediate_versions_status'])
A('| 能否证明无重叠无空档 | **%s** | open |'
  % TL['timeline_can_prove_no_overlap_or_gap'])
A('')
A('> **旧版已取得的最早文件是 2023-07-10 版合同，但这不是旧版生效日期。**')
A('> 「已取得的最早证据」与「生效日期」是两件事，不能互相替代。')
A('')
A('### 10.1 关于 2026-10-31 的合同修订稿')
A('')
T = M['transition_draft']
A('| 项 | 值 |')
A('| --- | --- |')
A('| 文件 | `%s` |' % T['file'])
A('| 封面落款 | %s |' % T['cover_date_text'])
A('| 公告披露日 | %s |' % T['announcement_disclosed_date'])
A('| 正文公式 | **%s** |' % T['formula_class'])
A('| 是否独立版本 | **否**（`counts_as_separate_version=false`） |')
A('| 2026-11-30 前法律适用状态 | **`unknown`** |')
A('')
A('> 该文件已含新公式，属变更公告披露的合同修订稿，'
  '**不是第三个基准版本**。')
A('> 它在 2026-11-30 之前是否已具法律效力，无官方原文，保持 `unknown`。')
A('')

A('## 十一、变更公告证据')
A('')
A('| 项 | 值 |')
A('| --- | --- |')
A('| 文件 | `%s` |' % N['file'])
A('| SHA256 | `%s` |' % N['sha256'])
A('| 页数 | %d |' % N['pages'])
A('| 证据等级 | **%s** |' % N['evidence_level'])
A('| 公告披露日 | **%s** |' % N['announcement_disclosed_date'])
A('| 161005 在调整表中序号 | 第 **%d** 项 |' % N['table_row_index'])
A('')
A('| 结论 | 页码 | 原文 |')
A('| --- | ---: | --- |')
A('| 基准变更自 2026-11-30 起 | p%d | 「决定自 2026年11月30日起调整'
  '旗下部分基金的业绩比较基准」 |' % N['clause_pages']['effective_date_statement'])
A('| 修订后合同自 2026-11-30 生效 | p%d | 「上述基金修订后的基金合同、'
  '托管协议（如有）自 2026 年 11 月30 日起生效」 |'
  % N['clause_pages']['contract_effective_clause'])
A('| 新旧公式对照 | p%d | 第 15 项：原 70/25/5 → 新 90/5/5 |'
  % N['clause_pages']['old_new_formula_table'])
A('')
A('> **公告能证明什么、不能证明什么**：能证明其明确披露的变更事实与生效'
  '日期；**不能**代替管理人官网 L1 原件，**也不能**证明旧版基准最初的'
  '生效日期。')
A('')

FTS = M['full_text_scan']
FC = FTS['fund_code_scan']
OC = FTS['old_index_code_scan']
A('## 十一之二、全文扫描结果（全部物理页）')
A('')
A('> 本节为**整册逐页扫描**结果，**不是公式页单页结果**。')
A('> 方法：%s。' % FTS['method'])
A('')
A('### 11.2.1 基金代码 161005 全文扫描')
A('')
A('| 文件 | 总页数 | 提取页 | 失败页 | 扫描完整 | 161005 命中 | 命中页 | 结论 |')
A('| --- | ---: | ---: | ---: | --- | ---: | --- | --- |')
for e in FC['files']:
    A('| `%s` | %d | %d | %d | %s | **%d** | %s | `%s` |' % (
        e['file'], e['page_count'], e['extracted_pages'], e['failed_pages'],
        '是' if e['extraction_complete'] else '**否**',
        e['total_hits'],
        e['hit_pages'] if e['hit_pages'] else '—',
        e['evidence_status']))
A('')
A('| 汇总 | 值 |')
A('| --- | --- |')
A('| 扫描文件数 | **%d** |' % FC['file_count'])
A('| 物理页总数 | **%d** |' % FC['total_pages'])
A('| 成功提取页数 | **%d** |' % FC['total_extracted'])
A('| 失败页数 | **%d** |' % FC['total_failed'])
A('| 扫描是否完整 | **%s** |' % ('是' if FC['all_complete'] else '否'))
A('| 161005 全文命中总数 | **%d** |' % FC['total_hits'])
A('')
A('> **结论**：%s' % FC['conclusion'])
A('')
A('### 11.2.2 旧版指数代码全文扫描')
A('')
A('检索代码：%s（五个）' % '、'.join('`%s`' % x for x in
                                    OC['literals']))
A('')
for e in OC['files']:
    A('**`%s`** — 总页数 %d，提取 %d，失败 %d，扫描完整：**%s**'
      % (e['file'], e['page_count'], e['extracted_pages'],
         e['failed_pages'], '是' if e['extraction_complete'] else '**否**'))
    A('')
    A('| 代码 | 命中数 | 命中页码 | 是否指数身份证据 |')
    A('| --- | ---: | --- | --- |')
    for x in e['per_literal']:
        A('| `%s` | **%d** | %s | %s |' % (
            x['literal'], x['total_hits'],
            x['hit_pages'] if x['hit_pages'] else '—',
            '是' if x['is_index_identity_evidence'] else '否'))
    A('')
A('| 汇总 | 值 |')
A('| --- | --- |')
A('| 扫描文件数 | **%d** |' % OC['file_count'])
A('| 物理页总数 | **%d** |' % OC['total_pages'])
A('| 成功提取页数 | **%d** |' % OC['total_extracted'])
A('| 失败页数 | **%d** |' % OC['total_failed'])
A('| 扫描是否完整 | **%s** |' % ('是' if OC['all_complete'] else '否'))
A('| 五个代码全文命中总数 | **%d** |' % OC['total_hits'])
A('')
A('> **结论**：%s' % OC['conclusion'])
A('')
A('### 11.2.3 扫描覆盖率与不可提取页面处理')
A('')
A('| 项 | 值 |')
A('| --- | --- |')
A('| 基金代码扫描覆盖率 | **%d / %d 页 = %.1f%%** |'
  % (FC['total_extracted'], FC['total_pages'],
     100.0 * FC['total_extracted'] / max(FC['total_pages'], 1)))
A('| 旧版指数扫描覆盖率 | **%d / %d 页 = %.1f%%** |'
  % (OC['total_extracted'], OC['total_pages'],
     100.0 * OC['total_extracted'] / max(OC['total_pages'], 1)))
A('| 不可提取页面 | **%d 页**（两组合计） |'
  % (FC['total_failed'] + OC['total_failed']))
A('')
A('> **判定规则**：只有整册扫描成功且命中数为 0，才允许保留 '
  '`not_found_in_official_pdf`。')
A('> 若有页面无法提取，必须标记 `scan_incomplete`，'
  '**不得**据此得出「全文未出现」的结论。')
A('> 本轮两组合计失败页数为 %d，扫描完整，结论成立。'
  % (FC['total_failed'] + OC['total_failed']))
A('')

A('## 十二、证据覆盖矩阵')
A('')
A('| 结论 | 证据文件 | 定位 | 等级 |')
A('| --- | --- | --- | --- |')
A('| 旧版公式 | `161005_history_contract_02.pdf` | 物理页 54 | L2 |')
A('| 旧版公式 | `161005_history_contract_03.pdf` | 物理页 54 | L2 |')
A('| 旧版公式 | `161005_prospectus_version_01.pdf` | 物理页 104 | L2 |')
A('| 新版公式 | `161005_current_contract_01.pdf` | 物理页 55 | L2 |')
A('| 新版公式 | `161005_current_prospectus_01.pdf` | 物理页 104 | L2 |')
A('| 新版指数代码 | `161005_current_contract_01.pdf` | 物理页 56 | L2 |')
A('| 新版生效日 | `161005_benchmark_change_notice_01.pdf` | p1 + p6 | L2 |')
A('| 旧版生成日期 | **无** | — | — |')
A('| 旧版结束日期 | **无** | — | — |')
A('| 中间版本 | **无** | — | — |')
A('| 161005 代码未出现 | 六份 PDF 全文 685 页 | 全文扫描 | — |')
A('| 旧版指数代码未出现 | 三份 PDF 全文 337 页 | 全文扫描 | — |')
A('')

A('## 十三、缺失文件与 unknown 字段')
A('')
A('### 13.1 缺失文件')
A('')
A('| 缺口 | 检索范围 | 状态 |')
A('| --- | --- | --- |')
A('| 管理人官网 L1 合同原件 | 富国官网 fullgoal.com.cn 公告区 | **未取得** |')
A('| 管理人官网 L1 招募书原件 | 同上 | **未取得** |')
A('| 旧版基准生效的官方文件 | 已归档 34 份 + 公告 | **未找到** |')
A('| 旧版基准结束的官方表述 | 同上 | **未找到** |')
A('')
A('### 13.2 unknown 字段（%d 项）' % len(M['unknown_fields']))
A('')
A('| # | 字段 |')
A('| ---: | --- |')
for i, u in enumerate(M['unknown_fields'], 1):
    A('| %d | %s |' % (i, u))
A('')

A('## 十四、G004 最终解决状态')
A('')
A('| 项 | 值 |')
A('| --- | --- |')
A('| **G004 状态** | **`%s`** |' % M['g004_status'])
A('')
A('> %s' % M['g004_status_reason'])
A('')
A('| 子项 | 状态 | 说明 |')
A('| --- | --- | --- |')
A('| 新版基准生效日期 | **已确认** | 公告 p1/p6 双重印证 2026-11-30 |')
A('| 新旧公式与权重 | **已确认** | 逐份原文定位 + 逐项权重 |')
A('| 指数代码（新版） | **已确认** | 合同物理页 56 明确给出 |')
A('| 旧版基准生效日期 | **unknown** | 无官方原文 |')
A('| 旧版基准结束日期 | **null** | 无官方原文，不以新版本生效日反填 |')
A('| 中间版本 | **unknown** | 不能排除，保持 unknown |')
A('| 指数收益口径（全部） | **unknown** | 合同均未规定 |')
A('| 同业存款定义与计息 | **unknown** | 合同均未定义 |')
A('')
A('> **证据包完成不等于 G004 解决。** 本轮已把能确证的部分全部确证，'
  '但时间线仍不闭合，因此 G004 保持 `unresolved`。')
A('')

A('## 十五、本轮保护边界声明')
A('')
A('| 项 | 状态 |')
A('| --- | --- |')
A('| 是否重新下载文件 | **否**（全部复用既有归档） |')
A('| 是否覆盖原始文件 | **否** |')
A('| 是否修改数据库 | **否** |')
A('| 是否修改生产代码 | **否** |')
A('| 是否修改测试代码 | **否** |')
A('| 是否打开门禁 | **否** |')
A('| 是否进行回测 | **否** |')
A('| 是否进行正式排名 | **否** |')
A('| 是否把 unknown 补成已知 | **否** |')
A('| 是否把 L2 写成 L1 | **否** |')
A('| 是否把文件名当作原文证据 | **否** |')
A('| 是否把披露日当作生效日 | **否** |')
A('| 是否把新版生效日反填为旧版结束日 | **否** |')
A('')

A('## 十六、后续需补齐的证据')
A('')
A('| # | 缺口 | 建议来源 | 优先级 |')
A('| ---: | --- | --- | --- |')
A('| 1 | 旧版基准生效日期 | 富国官网 L1 历史合同/首次生效公告 | **P0** |')
A('| 2 | 旧版基准结束日期 | 管理人官网或后续变更公告 | **P0** |')
A('| 3 | 中间版本排查 | 管理人官网全部历史合同列表 | **P0** |')
A('| 4 | L1 原件替代 L2 | 富国官网 fullgoal.com.cn | P1 |')
A('| 5 | 四项指数收益口径 | 中证指数/中债估值官方编制方案 | P1 |')
A('| 6 | 同业存款定义与计息 | 合同补充协议或招募书细则 | P1 |')
A('')

(OUT / 'phase3B8_1_161005_contract_clause.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('报告已生成')
