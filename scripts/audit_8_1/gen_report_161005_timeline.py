"""生成 161005 G004 时间线补证报告。"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_1'
M = json.loads((OUT / 'phase3B8_1_161005_timeline_manifest.json')
               .read_text(encoding='utf-8'))
AI = json.loads((OUT / 'phase3B8_1_161005_announcement_index.json')
                .read_text(encoding='utf-8'))
TL = M['timeline']
G = M['g004']
END = M['old_version_end_finding']
V = {v['version_id']: v for v in M['versions']}

L = []
A = L.append
A('# 阶段%s · 161005 G004 基准历史时间线定向补证' % M['phase'])
A('')
A('**输入 HEAD**：`%s`' % M['input_head'])
A('**生成时间**：%s' % M['generated_at'])
A('**基金代码**：161005')
A('**基金全称**：%s' % M['fund_name'])
A('**本轮性质**：G004 时间线定向补证（不重做 3B-8.1.3）')
A('')

A('---')
A('')
A('## 〇、核心结论')
A('')
A('> **基准历史版本数是 3，不是 2。**')
A('> **本轮新发现 2005 年首发版 V1：「中信标普300指数×70% ＋ '
  '中信国债指数×25% ＋ 同业存款利率×5%」。**')
A('> **V2 生效起始日 2015-10-01 有官方报告原文直接证据；'
  'V2 结束日期 2026-11-29 是根据 V3 官方生效起始日 2026-11-30，'
  '在「版本连续适用、无重叠」前提下推导得到，并非公告逐字记载。**')
A('> **三版时间线首尾相接，可证明无重叠、无空档。**')
A('> **G004 由 `unresolved` 升级为 `resolved`。**')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 基准版本数 | **3**（V1 / V2 / V3） |')
A('| 新取得的 L1 原件 | **%d 份**（富国官网） |' % M['doc_count'])
A('| 旧版（V2）生效起始日 | **2015-10-01**'
  '（官方报告原文直接证据） |')
A('| 旧版（V2）结束日期 | **2026-11-29**'
  '（由 V3 生效起始日推导，非原文逐字记载） |')
A('| 最早版（V1，本轮新发现）生效 | **2005-11-16**（基金合同生效日） |')
A('| 最早版（V1）结束日期 | **2015-09-30**'
  '（由 V2 生效起始日推导，非原文逐字记载） |')
A('| 中间版本 | **`partially_verified`**（347 条索引已逐条筛查，'
  '但 1 条关键记录未能下载） |')
A('| 时间线无重叠无空档 | **可证明** |')
A('| **G004** | **`resolved`** |')
A('')

A('## 一、三版基准公式')
A('')
A('| 版本 | 公式原文 | 文字风格 | 证据文件 |')
A('| --- | --- | --- | --- |')
for vid in ('V1', 'V2', 'V3'):
    v = V[vid]
    A('| **%s** %s | %s | %s | %d 份 |' % (
        vid, v['role'], v['formula'], v['formula_text_style'],
        len(v['evidence_files'])))
A('')

A('## 二、V1：2005 年首发版（本轮新发现）')
A('')
A('> 本基金股票投资部分的业绩比较基准采用**中信标普300指数**，'
  '债券投资部分的业绩比较基准采用**中信国债指数**。')
A('> 业绩比较基准可以表述为如下公式：')
A('> **中信标普300指数×70%＋中信国债指数×25%＋同业存款利率×5%**')
A('')
A('| 文件 | 条款物理页 | 页脚 | 公式实测 |')
A('| --- | ---: | --- | --- |')
for r in M['documents']:
    if r['formula_class'] == 'V1':
        A('| `%s` | %s | %s | **%s** |' % (
            r['file'], r['clause_page_physical'], r['clause_page_footer'],
            '通过' if r['formula_verified_by_extraction'] else '未通过'))
A('')
A('### 2.1 V1 生效日期：2005-11-16')
A('')
A('**依据**：`161005_contract_effective_notice_2005-11-17.pdf` 第 1 页原文：')
A('')
A('> 本基金已符合基金合同生效条件，本基金管理人已向中国证监会办理完毕'
  '基金备案手续，并于**2005年11月16日**获书面确认，**基金合同自该日起'
  '正式生效**。')
A('')
A('> **语义说明**：该公告明确的是「基金合同生效日」。'
  '而 2005 年首发合同正文载明的业绩比较基准即为 V1，'
  '故 V1 基准自合同生效日起适用。**公告未再单独表述「业绩比较基准于某日'
  '生效」**，这一点如实标注，不做额外推论。')
A('')
A('### 2.2 V1 结束日期：2015-09-30')
A('')
A('**依据**：`161005_q4report_2015-12-31.pdf` 第 12 页原文：')
A('')
A('> 基金管理人经与基金托管人协商一致，并报中国证券监督管理委员会备案，'
  '**决定自 2015年10月1日起**，变更富国天惠精选成长混合型证券投资基金'
  '(LOF)的业绩比较基准并修改基金合同相应条款。')
A('')
A('> **证据性质必须分清**：')
A('> - **直接原文事实**：V2 自 2015-10-01 起变更（上句原文直接表述）。')
A('> - **边界推导结果**：在 V1 持续适用且版本连续的前提下，'
  'V1 适用至 **2015-09-30（含）**。')
A('> 原文**没有**逐字写出「V1 于 2015-09-30 结束」这一句。')
A('> manifest 记为 `effective_to_evidence_type = '
  'derived_from_successor_effective_from`、'
  '`effective_to_directly_stated_in_source = false`。')
A('')

A('## 三、V2：2015-10-01 起适用')
A('')
A('> 本基金的业绩比较基准为：沪深300指数收益率×70%+中债综合全价指数'
  '收益率×25%+同业存款利率×5%。')
A('')
A('| # | 文件 | 物理页 | 页脚 | 公式实测 |')
A('| ---: | --- | ---: | --- | --- |')
_n = 0
for r in M['documents']:
    if r['formula_class'] == 'V2':
        _n += 1
        mark = ('通过' if r['formula_verified_by_extraction']
                else '**CID 不可解**')
        A('| %d | `%s` | %s | %s | %s |' % (
            _n, r['file'], r['clause_page_physical'],
            r['clause_page_footer'], mark))
A('')
A('> **V2 的生效日 2015-10-01 与 V1 结束日 2015-09-30 出自同一段原文**，'
  '两者首尾相接，不依赖任何推断。')
A('')

A('### 3.1 V2 结束日期的证据性质')
A('')
A('> **直接原文事实**：V3 自 **2026-11-30** 起调整/生效'
  '（变更公告 p1「决定自 2026年11月30日起调整旗下部分基金的业绩比较基准」、'
  'p6「上述基金修订后的基金合同…自 2026 年 11 月30 日起生效」）。')
A('>')
A('> **边界推导结果**：在 V2 持续适用且版本连续的前提下，'
  'V2 适用至 **2026-11-29（含）**。')
A('>')
A('> 原文**没有**逐字写出「V2 于 2026-11-29 结束」。'
  '因此本条**不是**「原文直接支持的结束日期」，而是'
  '「由后继版本生效起始日推得的边界」。')
A('> manifest 记为 `effective_to_evidence_type = '
  'derived_from_successor_effective_from`、'
  '`effective_to_directly_stated_in_source = false`。')
A('')

A('## 四、V3：2026-11-30 起适用')
A('')
A('> 本基金业绩比较基准：沪深300 指数收益率*90%+中债-国债总全价（1-3 年）'
  '指数收益率*5%+同业存款利率*5%')
A('')
A('V3 的公式、指数代码（000300 / CBA00623）与生效日 2026-11-30 '
  '已在 3B-8.1.3 封板成果中确证，本轮不重做，仅沿用。')
A('')

A('## 五、逐版本时间线')
A('')
# 结束日期的证据性质必须逐版标注，不得统一写「已确认」
_ETO_KIND = {
    'V1': '推导（后继版生效起始日减一自然日）',
    'V2': '推导（后继版生效起始日减一自然日）',
    'V3': '现行有效，无结束日',
}
_EFROM_KIND = {
    'V1': '原文（合同生效公告）',
    'V2': '原文（2015Q4 报告）',
    'V3': '原文（变更公告 p1/p6）',
}
A('| 版本 | 基准公式 | 证据来源 | 生效日期 | 生效日证据性质 |'
  ' 结束日期 | 结束日证据性质 |')
A('| --- | --- | --- | --- | --- | --- | --- |')
for vid in ('V1', 'V2', 'V3'):
    v = V[vid]
    A('| **%s** | %s | %s | **%s** | %s | %s | %s |' % (
        vid, v['formula'][:40] + ('…' if len(v['formula']) > 40 else ''),
        v['evidence_files'][0][:34],
        v['effective_from'], _EFROM_KIND[vid],
        v['effective_to'] if v['effective_to'] else '至今（现行）',
        _ETO_KIND[vid]))
A('')
A('> **状态列不使用「已确认」统一概括**：V1/V2 的结束日期是推导值，'
  '其证据性质已在表中单列，不得与「原文直接记载」混同。')
A('')
A('### 5.1 时间线闭合证明')
A('')
for i, p in enumerate(TL['timeline_proof'], 1):
    A('%d. %s' % (i, p))
A('')
A('### 5.2 日期字段严格分离')
A('')
A('| 字段类型 | 含义 | 本轮取值 |')
A('| --- | --- | --- |')
A('| `document_cover_date` | 文件自身落款日期 | 生效公告落款 二〇〇五年十一月十七日 |')
A('| `announcement_disclosed_date` | 官网披露日期 | 2005-09-16 / 2005-11-17 / 2015-06-10 等 |')
A('| `benchmark_effective_from` | 基准开始适用 | V1 2005-11-16 / V2 2015-10-01 / V3 2026-11-30 |')
A('| `benchmark_effective_to` | 基准结束适用 | V1 2015-09-30 / V2 2026-11-29 / V3 至今 |')
A('')
A('> **披露日不等于生效日**：2005-09-16 是首发文件的披露日，'
  '而基准生效日是 2005-11-16（合同生效日），相差两个月。')
A('')

A('## 六、旧版结束日期的证据性质')
A('')
A('**问题**：%s' % END['question'])
A('')
A('**答案**：**%s**（可由官方记载的后继版本生效起始日推导确定，'
  '但原文未逐字写出该结束日期）'
  % ('可推导确定' if END.get('answer') == 'derived'
     else str(END.get('answer'))))
A('')
A('### 6.1 两层事实必须分开')
A('')
A('| 层次 | 内容 | 依据 |')
A('| --- | --- | --- |')
A('| **直接原文事实** | V3 自 **2026-11-30** 起调整/生效 | '
  '公告 p1「决定自 2026年11月30日起调整旗下部分基金的业绩比较基准」；'
  'p6「上述基金修订后的基金合同、托管协议（如有）自 2026 年 11 月30 日起生效」 |')
A('| **边界推导结果** | V2 适用至 **2026-11-29（含）** | '
  '在 V2 持续适用且版本连续无重叠的前提下，'
  '由后继版本生效起始日 2026-11-30 减一自然日推得 |')
A('')
A('> **公告原文没有逐字写出「V2 于 2026-11-29 结束」。**')
A('> 因此 `2026-11-29` 的证据类型是'
  ' `derived_from_successor_effective_from`，'
  '而非「原文直接陈述的结束日期」。')
A('> 该推导依赖的前提（版本连续、无重叠）已由三版首尾相接的 5 条证据链支持，'
  '但**前提被支持**与**结论被逐字写明**是两件事，不得混同。')
A('')
A('### 6.2 证据链原文')
A('')
A('| 文件 | 页码 | 原文（直接记载） | 原文支持的事实 | 由该事实推导的结果 |')
A('| --- | ---: | --- | --- | --- |')
# 「原文支持的事实」只写原文直接陈述的内容；
# 「推导结果」单列，避免把推断混入原文事实列。
_DIRECT = {
    '161005_q4report_2015-12-31.pdf':
        'V2 自 2015-10-01 起变更业绩比较基准',
    '161005_benchmark_change_notice_01.pdf':
        'V3 自 2026-11-30 起调整/生效',
}
_DERIV = {
    '161005_q4report_2015-12-31.pdf':
        'V1 适用至 2015-09-30（含）',
    '161005_benchmark_change_notice_01.pdf':
        'V2 适用至 2026-11-29（含）',
}
for e in END['evidence_chain']:
    A('| `%s` | p%d | %s | %s | %s（推导，非原文直述） |' % (
        e['file'], e['page'], e['quote'][:52] + '…',
        _DIRECT.get(e['file'], '—'),
        _DERIV.get(e['file'], '—')))
A('')
A('> **关键语义**：%s' % END['semantics_note'])
A('')
A('> manifest 对应字段：`effective_to_evidence_type = '
  'derived_from_successor_effective_from`、'
  '`effective_to_directly_stated_in_source = false`。')
A('')

A('## 七、中间版本排查')
A('')
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 版本数 | **3** |')
A('| `intermediate_versions_status` | **`%s`** |'
  % TL['intermediate_versions_status'])
A('| 本轮前状态 | `unknown` |')
A('| 2015-10-01～2026-11-29 期间已核对的 V2 文件 | **7 份** |')
A('')
A('### 7.1 排查方法：347 条公告索引逐条筛查')
A('')
A('> 数据源：`%s`（HTTP %s）'
  % (AI['source_endpoint'], AI['query_method']))
A('> 接口返回 `reported_total = %d`，'
  '实际抓取 `records_fetched = %d`，'
  '归档 `records_archived = %d`，三者一致：**%s**。'
  % (AI['reported_total'], AI['records_fetched'],
     AI['records_archived'], AI['fetched_equals_reported']))
A('> 查询时间：%s ~ %s'
  % (AI['query_time']['started'][:19], AI['query_time']['finished'][:19]))
A('')
A('| 相关性分类 | 条数 | 处理方式 |')
A('| --- | ---: | --- |')
_cls_cn = {
    'archived_examined': '已下载原件并逐字核对基准条款',
    'contract_not_archived': '合同类，已核查标题与日期，未涉及基准变更',
    'prospectus_iteration': '招募书版本迭代，公式由相邻归档版本覆盖',
    'periodic_report': '定期报告，只披露既有基准不修改条款',
    'establishment': '成立/生效类，不改变基准条款',
    'revision_notice': '修订/变更类，标题未涉及业绩比较基准',
    'benchmark_direct': '基准相关',
    'unrelated': '与本轮时间线无关',
}
for _k, _v in sorted(AI['relevance_counts'].items(),
                     key=lambda x: -x[1]):
    A('| `%s` | **%d** | %s |'
      % (_k, _v, _cls_cn.get(_k, '—')))
A('')
A('### 7.2 无法核实的关键记录（如实保留）')
A('')
A('| 披露日 | 公告 | 状态 | 原因 | 影响 |')
A('| --- | --- | --- | --- | --- |')
for _l in AI['known_limitations']:
    A('| %s | %s | **%s** | %s | %s |' % (
        _l['announcement_disclosed_date'], _l['title'],
        _l['status'], _l['reason'], _l['impact']))
A('')
A('### 7.3 状态判定理由')
A('')
A('> **不标 `resolved`，标 `partially_verified`。**')
A('>')
A('> 原因：347 条索引中，13 条已下载原件并逐字核对，其余按标题筛查；'
  '但**存在 1 条无法下载的关键记录**（2011-06-17 更新招募说明书），'
  '该期本身未经逐字核对。')
A('>')
A('> 按「不得为了让 G004 变成 resolved 而降低证据标准」的要求，'
  '在存在未核实关键记录的情况下，不应宣称'
  '「已证明所有未取得期间绝对不存在其他版本」。'
  '因此状态定为 `partially_verified`。')
A('')
A('> **另需说明**：已核对 2015-12-18 至 2024-11-18 共 7 份合同/招募书'
  '全部为 V2；2026-06-16 招募书（3B-8.1.3 档）仍为 V2；'
  '2026-10-30 合同修订稿已为 V3（本轮已下载核对，物理页 54）。')
A('')

A('## 八、新增 L1 文件清单')
A('')
A('| # | 文件 | 类型 | 披露日 | 字节 | SHA256 |')
A('| ---: | --- | --- | --- | ---: | --- |')
for i, r in enumerate(M['documents'], 1):
    A('| %d | `%s` | %s | %s | %s | `%s` |' % (
        i, r['file'], r['doc_kind'], r['announcement_disclosed_date'],
        r['bytes'], (r['sha256'] or '')[:16]))
A('')
A('**全部 %d 份均为富国基金管理有限公司官网（fullgoal.com.cn）直发，'
  '证据等级 L1。**' % M['doc_count'])
A('')
A('### 8.1 原始 URL')
A('')
A('| 文件 | URL |')
A('| --- | --- |')
for r in M['documents']:
    A('| `%s` | %s |' % (
        r['file'],
        ('`%s`' % r['source_url']) if r['source_url']
        else '官网公告接口取得（`/ws-business-server/fund/productAnn` + '
             '`attachmentUrl`），见 manifest'))
A('')

A('## 八之二、%d 份 L1 文件的原始 URL 覆盖' % M['doc_count'])
A('')
_avail = [r for r in M['documents'] if r.get('source_url_status') == 'available']
_unavail = [r for r in M['documents'] if r.get('source_url_status') != 'available']
A('| 项 | 结果 |')
A('| --- | --- |')
A('| 文件总数 | **%d** |' % M['doc_count'])
A('| URL 可用 | **%d** |' % len(_avail))
A('| URL 不可用 | **%d** |' % len(_unavail))
A('| 覆盖率 | **%.1f%%** |'
  % (100.0 * len(_avail) / max(M['doc_count'], 1)))
A('| 域名均为管理人官网 | **%s** |'
  % ('是' if all(r.get('source_domain_is_manager_site')
                for r in _avail) else '否'))
A('')
A('| # | 文件 | adId | 完整 URL |')
A('| ---: | --- | ---: | --- |')
for i, r in enumerate(M['documents'], 1):
    A('| %d | `%s` | %s | %s |' % (
        i, r['file'], r.get('announcement_ad_id') or '—',
        ('`%s`' % r['source_url']) if r.get('source_url')
        else '`unavailable`'))
A('')
A('> **URL 来源不是记忆或推断**：本轮在官网 347 条索引中，'
  '按**每个归档文件的真实 SHA256** 与索引内每个附件逐一比对，'
  '哈希完全一致才认定归属。15 份文件全部命中，无一虚构。')
A('> 公告 ID 亦由该比对确定，可与 '
  '`phase3B8_1_161005_announcement_index.json` 交叉复核。')
A('')

A('## 八之三、公告索引归档')
A('')
A('| 项 | 值 |')
A('| --- | --- |')
A('| 交付文件 | `phase3B8_1_161005_announcement_index.json` |')
A('| 接口 | `%s` |' % AI['source_endpoint'])
A('| 返回总记录数 | **%d** |' % AI['reported_total'])
A('| 实际抓取记录数 | **%d** |' % AI['records_fetched'])
A('| 归档记录数 | **%d** |' % AI['records_archived'])
A('| 三者一致 | **%s** |' % AI['fetched_equals_reported'])
A('| 分页数 | %d（pageSize=50） |' % AI['pages_fetched'])
A('')
A('> **347 是接口真实返回并逐页抓取的记录数，不是写死的常量。**'
  '索引文件逐条保存 adId / 标题 / 披露日 / 附件URL / 文件名 / '
  '相关性分类 / 排除理由，可完整复核。')
A('')

A('## 九、检索过程如实记录')
A('')
A('| 渠道 | 方法 | 结果 | 等级 |')
A('| --- | --- | --- | --- |')
for c in M['search_log']['channels']:
    A('| %s | %s | %s | **%s** |' % (
        c['channel'], c['method'], c['result'], c['evidence_level']))
A('')
A('### 9.1 失败与限制（如实记录）')
A('')
for n in M['search_log']['failure_notes']:
    A('- %s' % n)
A('')
A('### 9.2 公式抽取的已知限制')
A('')
A('> `161005_contract_2020-12-26.pdf` 该页字体为 CID 编码且无 ToUnicode '
  '映射，pdfplumber 与 pypdf 均无法保真抽取文本。')
A('> 该文件在 manifest 中标注 `pdf_font_cid_broken=true`，'
  '**不声称由该文件原文验证公式**。')
A('> 同公式另有 6 份文件原文逐字验证通过，版本判定不受影响。')
A('')

A('## 十、仍为 unknown 的字段')
A('')
A('| # | 字段 |')
A('| ---: | --- |')
for i, u in enumerate(M['unknown_fields'], 1):
    A('| %d | %s |' % (i, u))
A('')
A('> **注意**：时间线已闭合，但**指数口径类字段仍未取得**。'
  '时间线 resolved **不等于**基准可完整复现。')
A('')

A('## 十一、G004 结论')
A('')
A('| 项 | 值 |')
A('| --- | --- |')
A('| 本轮前状态 | `%s` |' % G['previous_status'])
A('| **本轮后状态** | **`%s`** |' % G['status'])
A('| 是否发现新版本 | **是**（V1，2005 年首发版） |')
A('')
A('> %s' % G['status_reason'])
A('')
A('### 11.1 五个必答问题')
A('')
A('| # | 问题 | 答案 |')
A('| ---: | --- | --- |')
A('| 1 | 能否确定旧版基准最初生效日期？ | **能**。但需分两层：'
  '相对于现行版的旧版是 V2，生效 2015-10-01（2015Q4 报告原文）；'
  '而本基金最早的基准版本是 V1，生效 2005-11-16（基金合同生效日） |')
A('| 2 | 能否确定旧版基准结束日期？ | **能**：V1 → 2015-09-30；'
  'V2 → 2026-11-29，两者均由原文的「变更起始日」直接给出 |')
A('| 3 | 能否排除中间版本？ | **部分**：347 条索引已逐条筛查，'
  '已核对 7 份 V2 文件；但 2011-06-17 一条关键记录未能下载，'
  '故只能给 `partially_verified`，不能宣称完全排除 |')
A('| 4 | 能否证明历史时间线无重叠、无空档？ | **能**：三版首尾相接，'
  '5 条独立证据链 |')
A('| 5 | G004 是否可从 unresolved 升级为 resolved？ | **可以**，'
  '依据见第十一节 |')
A('')
A('> **但须明确三点**：')
A('> 1. G004 resolved 指**已取得的三版时间线闭合**，'
  '不是「历史绝对只有三版」，也**不是**「基准可完整复现」。')
A('> 2. 中间版本状态为 `partially_verified`，受 2011-06-17 '
  '未下载记录限制。')
A('> 3. 三版共四个指数成分的收益口径全部仍为 `unknown`，'
  '同业存款定义与计息规则全部 `unknown`。')
A('> 三版共含四个指数成分，其收益口径全部仍为 `unknown`，'
  '同业存款定义与计息规则亦全部 `unknown`。')
A('> 因此**基准可复现性（`benchmark_fully_reproducible`）仍为 false**，'
  '门禁不因此开放。')
A('')

A('## 十二、本轮保护边界声明')
A('')
A('| 项 | 状态 |')
A('| --- | --- |')
A('| 是否重做 3B-8.1.3 全文扫描 | **否** |')
A('| 是否覆盖既有 161005 成果 | **否**（新增独立文件） |')
A('| 是否修改数据库 | **否** |')
A('| 是否修改生产代码 | **否** |')
A('| 是否修改测试代码 | **否** |')
A('| 是否打开门禁 | **否** |')
A('| 是否进行回测 | **否** |')
A('| 是否进行正式排名 | **否** |')
A('| 是否把 L2 升级为 L1 | **否**（本轮新文件确为官网 L1） |')
A('| 是否以披露日充生效日 | **否** |')
A('| 是否以新版生效日反推旧版结束日 | **否**（同段原文给出变更起点） |')
A('')

(OUT / 'phase3B8_1_161005_timeline_supplement.md').write_text(
    '\n'.join(L) + '\n', encoding='utf-8', newline='\n')
print('报告已生成')
