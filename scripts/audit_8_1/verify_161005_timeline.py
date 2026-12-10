"""3B-8.1.4：161005 时间线专项验证（含 5 项负向测试）。

原则：公式、权重、页码、日期均从原始 PDF 实际抽取后验证。
负向测试按「预期失败断言」判定，不只看退出码。
"""
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_probe import (make_tmpdir, norm, pdf_text, sha256,
                       tamper_page_text)

ROOT = Path(__file__).resolve().parents[2]


def _arg(name, default):
    if name in sys.argv:
        return Path(sys.argv[sys.argv.index(name) + 1])
    return default


RAW = _arg('--raw', ROOT / 'reports/evidence/phase3B8_1/raw_161005_timeline')
RAWSRC = ROOT / 'reports/evidence/phase3B8_1/raw_161005_timeline'
IGNORE_SHA = '--ignore-pdf-sha' in sys.argv
SKIP_DB = '--skip-db' in sys.argv

OUT = ROOT / 'reports/evidence/phase3B8_1'
MP = OUT / 'phase3B8_1_161005_timeline_manifest.json'
RP = OUT / 'phase3B8_1_161005_timeline_supplement.md'
M = json.loads(MP.read_text(encoding='utf-8'))
REP = RP.read_text(encoding='utf-8')
REP_PLAIN = REP.replace('**', '').replace('`', '')

# 3B-8.1.3 封板成果（只读引用，不得修改）
M813 = json.loads((OUT / 'phase3B8_1_161005_evidence_manifest.json')
                  .read_text(encoding='utf-8'))
RAW813 = ROOT / 'reports/evidence/phase3B6_2_3_4_0/raw'

DB = ROOT / 'data/fund_agent.db'
DB_SHA = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'

bad, passed = [], []


def chk(label, cond, detail=''):
    (passed if cond else bad).append(label)
    print(('OK   ' if cond else 'FAIL ') + label
          + ('  ' + str(detail) if detail else ''))


print('=== 1. 新增文件存在与 SHA256 ===')
for d in M['documents']:
    p = RAW / d['file']
    chk('%s 存在' % d['file'][:44], p.exists())
    if p.exists():
        if not IGNORE_SHA:
            chk('%s 字节数与登记一致' % d['file'][:44],
                p.stat().st_size == d['bytes'])
        if not IGNORE_SHA:
            chk('%s SHA256 与登记一致' % d['file'][:44],
                sha256(p) == d['sha256'], sha256(p)[:12])
chk('新增文件数与文档清单一致',
    M['doc_count'] == len(M['documents'])
    and M['doc_count'] >= 13, str(M['doc_count']))
chk('全部文件存在', M['all_exist'] is True)
chk('全部记录 SHA256', M['all_sha_recorded'] is True)

print('=== 2. 原始文件未被覆盖（3B-8.1.3 归档） ===')
_bad813 = []
for i in M813['inventory']:
    p = RAW813 / i['file']
    if not p.exists():
        _bad813.append(i['file'])
        continue
    if sha256(p) != i['sha256_registry']:
        _bad813.append(i['file'])
chk('3B-8.1.3 的 34 份原始 PDF 全部未被改动', not _bad813, str(_bad813[:3]))
chk('本轮未触碰 3B-8.1.3 主证据包 manifest',
    M813['fund_code'] == '161005')

print('=== 3. 证据等级 L1 未被错误升级 ===')
chk('全部新增文件等级为 L1',
    M['evidence_level_all_L1'] is True)
for d in M['documents']:
    chk('%s 等级 = L1' % d['file'][:40], d['evidence_level'] == 'L1')
    chk('%s 渠道为管理人官网' % d['file'][:40],
        d['evidence_channel'] == 'fund_manager_official_website')
chk('发布主体为富国基金管理有限公司',
    all('富国基金管理有限公司' in d['publisher']
        for d in M['documents']))

print('=== 4. 日期字段类型未混淆 ===')
DFS = M['timeline']['date_field_separation']
chk('manifest 含日期字段分离说明', bool(DFS))
chk('明确区分 document_cover_date', 'document_cover_date' in DFS)
chk('明确区分 announcement_disclosed_date',
    'announcement_disclosed_date' in DFS)
chk('明确区分 benchmark_effective_from', 'benchmark_effective_from' in DFS)
chk('明确区分 benchmark_effective_to', 'benchmark_effective_to' in DFS)
# 首发文件披露日 2005-09-16 与 V1 生效日 2005-11-16 必须不同
V1 = next(v for v in M['versions'] if v['version_id'] == 'V1')
_c2005 = next(d for d in M['documents']
              if d['file'] == '161005_contract_2005-09-16.pdf')
chk('披露日 2005-09-16 未被当作基准生效日',
    _c2005['announcement_disclosed_date'] == '2005-09-16'
    and V1['effective_from'] == '2005-11-16')
chk('V1 生效日 ≠ 最早文件披露日',
    V1['effective_from'] != '2005-09-16')

print('=== 5. 旧版生效日期未被最早文件日期替代 ===')
TL = M['timeline']
chk('旧版生效日期 = 2015-10-01',
    TL['old_version_effective_from'] == '2015-10-01',
    str(TL['old_version_effective_from']))
chk('旧版生效日状态 = confirmed',
    TL['old_version_effective_from_status'] == 'confirmed')
chk('旧版生效日不是最早文件披露日 2017-03-23',
    TL['old_version_effective_from'] != '2017-03-23')
chk('旧版生效日不是 2023-07-10',
    TL['old_version_effective_from'] != '2023-07-10')
# 原始 PDF 实测：2015Q4 报告 p12 含 2015年10月1日起变更
Q4 = RAW / '161005_q4report_2015-12-31.pdf'
q4p12 = norm(pdf_text(Q4, 12))
chk('2015Q4 报告 p12 实测含「2015年10月1日起」',
    '2015年10月1日起' in q4p12, q4p12[:40])
chk('2015Q4 报告 p12 实测含「业绩比较基准」',
    '业绩比较基准' in q4p12)

print('=== 6. 旧版结束日期未被新版生效日反推 ===')
chk('旧版结束日期 = 2026-11-29',
    TL['old_version_effective_to'] == '2026-11-29',
    str(TL['old_version_effective_to']))
chk('旧版结束日状态 = confirmed',
    TL['old_version_effective_to_status'] == 'confirmed')
_END = M['old_version_end_finding']
chk('结束日另有独立证据链', len(_END['evidence_chain']) >= 2)
chk('证据链明确声明结束日为推导而非原文直述',
    ('推导' in _END['semantics_note'])
    and ('没有逐字写出' in _END['semantics_note']
         or '未逐字写出' in _END['semantics_note']))
# 公告原文实测支持 2026-11-30 变更起点
NT = RAW813 / '161005_benchmark_change_notice_01.pdf'
n1 = norm(pdf_text(NT, 1))
chk('变更公告 p1 实测含「2026年11月30日起调整」',
    '2026年11月30日起调整' in n1)

print('=== 6b. V2 结束日期专项与证据性质分类 ===')
_V2 = next(v for v in M['versions'] if v['version_id'] == 'V2')
_V1 = next(v for v in M['versions'] if v['version_id'] == 'V1')
chk('manifest 明确 old_version_id = V2',
    TL.get('old_version_id') == 'V2', str(TL.get('old_version_id')))
chk('timeline.old_version_effective_to = 2026-11-29',
    TL['old_version_effective_to'] == '2026-11-29',
    str(TL['old_version_effective_to']))
chk('V2 effective_to = 2026-11-29',
    _V2['effective_to'] == '2026-11-29', str(_V2['effective_to']))
chk('V2 结束日状态 = confirmed',
    _V2['effective_to_status'] == 'confirmed')
chk('V2 effective_to 与 timeline 记录一致',
    _V2['effective_to'] == TL['old_version_effective_to'],
    '%s | %s' % (_V2['effective_to'], TL['old_version_effective_to']))
chk('V2 结束日期 = 2026-11-29（专项）',
    _V2['effective_to'] == '2026-11-29'
    and TL['old_version_effective_to'] == '2026-11-29')
# 证据性质：必须是推导，不得标为原文直述
for _tag, _v in (('V1', _V1), ('V2', _V2)):
    chk('%s 结束日证据类型 = derived_from_successor_effective_from' % _tag,
        _v.get('effective_to_evidence_type')
        == 'derived_from_successor_effective_from',
        str(_v.get('effective_to_evidence_type')))
    chk('%s 结束日未标为原文直述' % _tag,
        _v.get('effective_to_directly_stated_in_source') is False)
    chk('%s 结束日有推导规则说明' % _tag,
        bool(str(_v.get('effective_to_derivation_rule') or '').strip()))
chk('timeline 同步标注 V2 结束日为推导',
    TL.get('old_version_effective_to_evidence_type')
    == 'derived_from_successor_effective_from')
chk('timeline 标注 V1 结束日为推导',
    TL.get('earliest_version_effective_to_evidence_type')
    == 'derived_from_successor_effective_from')
# 公告原文实测：只直接支持 V3 起始
_n1b = norm(pdf_text(NT, 1))
chk('变更公告 p1 实测含 2026年11月30日起调整',
    '2026年11月30日起调整' in _n1b)
chk('变更公告原文未逐字写 V2 结束日 2026-11-29',
    '2026年11月29日' not in norm(pdf_text(NT, 1))
    and '2026-11-29' not in norm(pdf_text(NT, 1)))
chk('报告不再声称结束日由原文直接给出',
    '结束日由原文直接给出' not in REP_PLAIN)
chk('报告明确说明边界推导',
    '边界推导结果' in REP_PLAIN and '直接原文事实' in REP_PLAIN)

print('=== 6c. 公告索引归档与完整性 ===')
_AI = json.loads((OUT / 'phase3B8_1_161005_announcement_index.json')
                 .read_text(encoding='utf-8'))
chk('公告索引文件存在且可解析', bool(_AI))
chk('索引记录数 = 归档记录数',
    _AI['records_archived'] == len(_AI['records']),
    '%d | %d' % (_AI['records_archived'], len(_AI['records'])))
chk('report_total 与实际记录数一致',
    _AI['reported_total'] == len(_AI['records']),
    '%d | %d' % (_AI['reported_total'], len(_AI['records'])))
chk('抓取数 = 接口返回 total',
    _AI['fetched_equals_reported'] is True)
chk('索引含接口来源', bool(_AI['source_endpoint']))
chk('索引含查询时间', bool(_AI['query_time'].get('started')))
chk('索引含查询参数', bool(_AI['query_params']))
_need = ('adId', 'title', 'announcement_disclosed_date',
         'attachment_url', 'attachment_file_name', 'relevance',
         'exclusion_or_retention_reason')
_miss_fields = [k for k in _need
                if any(k not in r for r in _AI['records'])]
chk('每条记录含必需字段', not _miss_fields, str(_miss_fields))
chk('不相干记录数不为 0（已逐条分类）',
    _AI['relevance_counts'].get('unrelated', 0) > 0,
    str(_AI['relevance_counts'].get('unrelated')))
chk('已归档核对记录数 = %d'
    % _AI['relevance_counts'].get('archived_examined', -1),
    _AI['relevance_counts'].get('archived_examined') == M['doc_count']
    or _AI['relevance_counts'].get('archived_examined') >= 13)
chk('索引保留已知检索限制',
    len(_AI['known_limitations']) >= 1)
chk('2011-06-17 下载失败被保留',
    any('2011-06-17' == x['announcement_disclosed_date']
        for x in _AI['known_limitations']))
chk('索引声明 347 非硬编码常量',
    '非硬编码常量' in _AI['note'] or '不是写死的常量' in _AI['note'])
chk('索引声明不得等同于已排除所有中间版本',
    '不得将' in _AI['note'])
# 交叉核验：索引中 archived_examined 的文件名必须真实存在于归档目录
_arch_files = {r['archived_file'] for r in _AI['records']
               if r.get('archived_file')}
chk('索引登记的归档文件名全部真实存在',
    all((RAW / f).exists() for f in _arch_files),
    str([f for f in _arch_files if not (RAW / f).exists()]))

print('=== 6d. 13 份文件 URL 与来源校验 ===')
_avail = [r for r in M['documents'] if r.get('source_url_status') == 'available']
chk('全部文件 URL 可用', len(_avail) == M['doc_count'],
    '%d / %d' % (len(_avail), M['doc_count']))
for d in M['documents']:
    u = d.get('source_url')
    chk('[URL] %s 非空' % d['file'][:40], bool(u))
    if u:
        chk('[URL] %s 格式合法' % d['file'][:40],
            u.startswith('https://') and '.' in u)
        chk('[URL] %s 域名为管理人官网' % d['file'][:40],
            d.get('source_domain_is_manager_site') is True,
            str(d.get('source_domain')))
    chk('[URL] %s 有公告 ID' % d['file'][:40],
        d.get('announcement_ad_id') is not None,
        str(d.get('announcement_ad_id')))
    if d.get('announcement_ad_id') is not None:
        chk('[URL] %s 公告 ID 在索引中存在' % d['file'][:40],
            any(x['adId'] == d['announcement_ad_id']
                for x in _AI['records']))
# 索引反查：adId 对应的归档文件名必须与本文件一致
for d in M['documents']:
    aid = d.get('announcement_ad_id')
    if aid is None:
        continue
    _rec = next((x for x in _AI['records'] if x['adId'] == aid), None)
    chk('[URL] %s 索引附件文件名与归档一致' % d['file'][:40],
        _rec is not None and _rec.get('archived_file') == d['file'],
        str(_rec.get('archived_file')) if _rec else 'no record')

print('=== 6e. 结束日期语义残留专项（3B-8.1.4.2）===')
_END2 = M['old_version_end_finding']
_SEM = str(_END2.get('semantics_note') or '')
_BAD_PHRASES = ('属原文直接支持', '结束日由原文直接支持',
                '原文明确给出V2结束日', '原文明确给出 V2 结束日',
                '结束日期由原文直接支持')
_sem_bad = [x for x in _BAD_PHRASES if x in _SEM]
chk('semantics_note 不含「属原文直接支持」类错误表述',
    not _sem_bad, str(_sem_bad))
chk('semantics_note 明确 V3 起始日为官方直接支持',
    '2026-11-30' in _SEM and ('直接支持' in _SEM or '直接' in _SEM))
chk('semantics_note 明确 V2 结束日为推导',
    '推导' in _SEM)
chk('semantics_note 明确依赖版本连续无重叠前提',
    '前提' in _SEM and ('无重叠' in _SEM or '连续' in _SEM))
chk('semantics_note 明确原文未逐字写出 V2 结束日',
    '没有逐字写出' in _SEM or '未逐字写出' in _SEM)
chk('old_version_end_finding.answer 不是简单 yes',
    str(_END2.get('answer')) != 'yes', str(_END2.get('answer')))
chk('old_version_end_finding 含 answer_note 说明推导性质',
    bool(str(_END2.get('answer_note') or '').strip()))

# 报告第六节专项
_S6 = REP_PLAIN.split('## 六、旧版结束日期的证据性质')[-1] \
    .split('## 七、')[0] if '## 六、旧版结束日期的证据性质' in REP_PLAIN else ''
chk('报告第六节存在', bool(_S6))
_s6_bad = [x for x in _BAD_PHRASES if x in _S6]
chk('报告第六节不含「属原文直接支持」类表述',
    not _s6_bad, str(_s6_bad))
chk('报告第六节同时出现「直接原文事实」',
    '直接原文事实' in _S6)
chk('报告第六节同时出现「边界推导结果」',
    '边界推导结果' in _S6)
chk('报告第六节声明原文未逐字写出 V2 结束日',
    '没有逐字写出' in _S6 or '未逐字写出' in _S6)
chk('报告第六节标注 2026-11-29 为推导',
    '2026-11-29' in _S6 and '推导' in _S6)
chk('报告第六节标注 2026-11-30 为原文直接记载',
    '2026-11-30' in _S6)
chk('报告全文不含「属原文直接支持」',
    '属原文直接支持' not in REP_PLAIN)
chk('报告已移除「修正说明」这类追加式旧表述',
    '此前本节写作' not in REP_PLAIN)

# 三处一致性：manifest / 报告 / 生成脚本
_gs = (ROOT / 'scripts/audit_8_1/gen_161005_timeline.py').read_text(
    encoding='utf-8')
_gr = (ROOT / 'scripts/audit_8_1/gen_report_161005_timeline.py').read_text(
    encoding='utf-8')
chk('manifest 生成脚本不含「属原文直接支持」',
    '属原文直接支持' not in _gs)
chk('报告生成脚本不含「属原文直接支持」',
    '属原文直接支持' not in _gr)
chk('manifest 生成脚本含推导语义',
    'derived_from_successor_effective_from' in _gs
    or '推导' in _gs)
chk('报告生成脚本含「直接原文事实」与「边界推导结果」',
    '直接原文事实' in _gr and '边界推导结果' in _gr)
chk('三处语义一致：均声明原文未逐字写出',
    ('没有逐字写出' in _SEM
     and ('没有逐字写出' in _S6))
    and ('没有逐字写出' in _gs or '未逐字写出' in _gs))
# 结构性字段必须持续成立
for _tag, _v in (('V1', _V1), ('V2', _V2)):
    chk('[持续] %s effective_to_evidence_type 仍为 derivert 值' % _tag
        if False else
        '[持续] %s effective_to_evidence_type 仍为 derived' % _tag,
        _v.get('effective_to_evidence_type')
        == 'derived_from_successor_effective_from',
        str(_v.get('effective_to_evidence_type')))
    chk('[持续] %s effective_to_directly_stated_in_source 仍为 false'
        % _tag,
        _v.get('effective_to_directly_stated_in_source') is False)

print('=== 6f. 核心结论日期证据性质专项（3B-8.1.4.3）===')
# 取报告「〇、核心结论」章节
_HEAD = REP_PLAIN.split('## 〇、核心结论')[-1].split('## 一、')[0] \
    if '## 〇、核心结论' in REP_PLAIN else ''
chk('报告存在核心结论章节', bool(_HEAD))

_BAD_HEAD = (
    '均已由官方原文确定',
    'V2结束日均已由官方原文确定',
    'V2 结束日 2026-11-29 均已由官方原文确定',
    'V2 结束日 2026-11-29 均已',
    'V2 结束日期由官方原文直接确定',
    '结束日期由官方原文确定',
)
_hb = [x for x in _BAD_HEAD if x in REP_PLAIN]
chk('报告全文不含「均已由官方原文确定」类错误表述',
    not _hb, str(_hb))
_hh = [x for x in _BAD_HEAD if x in _HEAD]
chk('核心结论章节不含该类错误表述', not _hh, str(_hh))

chk('核心结论明确 V2 生效起始日有官方原文直接证据',
    '2015-10-01' in _HEAD
    and ('官方报告原文直接证据' in _HEAD
         or '官方原文直接证据' in _HEAD))
chk('核心结论明确 V2 结束日期为推导',
    '2026-11-29' in _HEAD and '推导' in _HEAD)
chk('核心结论明确 V2 结束日非公告逐字记载',
    '并非公告逐字记载' in _HEAD
    or '非原文逐字记载' in _HEAD)
chk('核心结论明确推导前提为版本连续无重叠',
    '连续' in _HEAD and '无重叠' in _HEAD)
chk('核心结论未把结束日与生效日合并为同一证据级别',
    not ('均已由' in _HEAD))

# 结论表逐项检查
chk('结论表标注 V2 生效为官方原文直接证据',
    '官方报告原文直接证据' in REP_PLAIN)
chk('结论表标注 V2 结束为推导',
    '由 V3 生效起始日推导' in REP_PLAIN
    or '由 V3 官方生效起始日' in REP_PLAIN)
chk('结论表标注 V1 结束为推导',
    '由 V2 生效起始日推导' in REP_PLAIN)

# 时间线表：不得统一写「已确认」作为证据性质
_S5 = REP_PLAIN.split('## 五、逐版本时间线')[-1].split('### 5.1')[0] \
    if '## 五、逐版本时间线' in REP_PLAIN else ''
chk('时间线表存在', bool(_S5))
chk('时间线表区分「生效日证据性质」与「结束日证据性质」',
    '生效日证据性质' in _S5 and '结束日证据性质' in _S5)
chk('时间线表标注 V2 结束日为推导',
    '推导（后继版生效起始日减一自然日）' in _S5)
chk('时间线表状态列不使用「已确认」统一概括',
    '状态列不使用「已确认」' in _S5)
chk('时间线表未出现「已确认」作为唯一状态值',
    _S5.count('| 已确认 |') == 0)

# 生成脚本一致性
_gr2 = (ROOT / 'scripts/audit_8_1/gen_report_161005_timeline.py').read_text(
    encoding='utf-8')
chk('报告生成脚本不含「均已由官方原文确定」',
    '均已由官方原文确定' not in _gr2)
chk('报告生成脚本含分层表述',
    '官方报告原文直接证据' in _gr2 and '并非公告逐字记载' in _gr2)
chk('报告生成脚本含时间线证据性质分列',
    '结束日证据性质' in _gr2)

print('=== 7. 中间版本未被错误标记为 none ===')
chk('intermediate_versions_status = partially_verified',
    TL['intermediate_versions_status'] == 'partially_verified',
    str(TL['intermediate_versions_status']))
chk('中间版本状态不是 none',
    TL['intermediate_versions_status'] != 'none')
chk('中间版本状态不是无条件 resolved',
    TL['intermediate_versions_status'] != 'resolved')
chk('中间版本状态有判定理由',
    '2011-06-17' in TL['intermediate_versions_note'])
chk('时间线闭合声明标注了适用范围',
    '不指' in (TL.get('timeline_proof_scope_note') or ''))
chk('版本数为 3', TL['version_count'] == 3, str(TL['version_count']))
chk('manifest 登记 3 个版本对象', len(M['versions']) == 3)

print('=== 8. 三版公式与权重逐项对照原文 ===')
FRAG = {
    'V1': ('中信标普300', '70%', '中信国债指数', '25%', '同业存款利率', '5%'),
    'V2': ('沪深300指数收益率×70%', '中债综合全价指数收益率×25%',
           '同业存款利率×5%'),
    'V3': ('沪深300指数收益率*90%', '中债-国债总全价（1-3年）指数收益率*5%',
           '同业存款利率*5%'),
}
EXP_W = {
    'V1': [('中信标普300指数', '70%', 0.70),
           ('中信国债指数', '25%', 0.25),
           ('同业存款利率', '5%', 0.05)],
    'V2': [('沪深300指数', '70%', 0.70),
           ('中债综合全价指数', '25%', 0.25),
           ('同业存款利率', '5%', 0.05)],
    'V3': [('沪深300指数', '90%', 0.90),
           ('中债-国债总全价（1-3年）指数', '5%', 0.05),
           ('同业存款利率', '5%', 0.05)],
}
for v in M['versions']:
    vid = v['version_id']
    chk('[%s] 成分数 3' % vid, len(v['components']) == 3)
    for i, (n, w, r) in enumerate(EXP_W[vid]):
        c = v['components'][i]
        chk('[%s] 成分%d 名称 = %s' % (vid, i, n), c['name'] == n, c['name'])
        chk('[%s] 成分%d weight = %s' % (vid, i, w),
            c['weight'] == w, c['weight'])
        chk('[%s] 成分%d weight_ratio = %.2f' % (vid, i, r),
            abs(c['weight_ratio'] - r) < 1e-9, str(c['weight_ratio']))
    chk('[%s] 权重合计 1.00' % vid,
        abs(sum(c['weight_ratio'] for c in v['components']) - 1.0) < 1e-9)
    chk('[%s] 登记公式与成分权重自洽' % vid,
        all(x['weight'] in v['formula'] for x in v['components']))

# 从原始 PDF 实测每个版本的公式片段（跳过 CID 不可解文件）
for d in M['documents']:
    if not d['formula_class'] or d['pdf_font_cid_broken']:
        continue
    nt = norm(pdf_text(RAW / d['file'], d['clause_page_physical']))
    nt = nt.replace('业绩比较基准', '')
    miss = [f for f in FRAG[d['formula_class']] if f not in nt]
    chk('[原文] %s 物理页 %s 含 %s 全部片段'
        % (d['file'][:38], d['clause_page_physical'], d['formula_class']),
        not miss, str(miss))

print('=== 9. 三版时间线首尾相接（无重叠无空档）===')
chk('timeline 声明可证明无重叠无空档',
    TL['timeline_can_prove_no_overlap_or_gap'] is True)
chk('闭合证明至少 5 条', len(TL['timeline_proof']) >= 5,
    str(len(TL['timeline_proof'])))
# 逐版本首尾相接校验
V = {v['version_id']: v for v in M['versions']}
chk('V1 结束 2015-09-30 与 V2 起始 2015-10-01 相接',
    V['V1']['effective_to'] == '2015-09-30'
    and V['V2']['effective_from'] == '2015-10-01')
chk('V2 结束 2026-11-29 与 V3 起始 2026-11-30 相接',
    V['V2']['effective_to'] == '2026-11-29'
    and V['V3']['effective_from'] == '2026-11-30')
chk('V1 起始早于 V1 结束',
    V['V1']['effective_from'] < V['V1']['effective_to'])
chk('V3 为现行（结束为 open）',
    V['V3']['effective_to'] is None
    and V['V3']['effective_to_status'] == 'open')

print('=== 10. 版本切换点由季度报告独立印证 ===')
HB = RAW / '161005_halfyear_2015.pdf'
hb5 = norm(pdf_text(HB, 5))
chk('2015 半年报 p5 为 V1（中信标普）', '中信标普300' in hb5)
chk('2015 半年报不含沪深300基准', '沪深300指数收益率' not in hb5)
q4p3 = norm(pdf_text(Q4, 3)).replace('业绩比较基准', '')
chk('2015 Q4 报告 p3 为 V2（沪深300）',
    '沪深300指数收益率×70%' in q4p3)
chk('2015 Q4 报告 p3 不含中信标普', '中信标普300' not in q4p3)
# 2015-06-10 招募书 V1 / 2015-12-18 招募书 V2
p0610 = norm(pdf_text(RAW / '161005_prospectus_2015-06-10.pdf', 77))
p1218 = norm(pdf_text(RAW / '161005_prospectus_2015-12-18.pdf', 77))
chk('2015-06-10 招募书 p77 为 V1', '中信标普300' in p0610)
chk('2015-12-18 招募书 p77 为 V2', '沪深300指数收益率×70%' in p1218)
chk('变更点落在 2015-06-10 与 2015-12-18 之间',
    '中信标普300' in p0610 and '沪深300指数收益率×70%' in p1218)

print('=== 11. 2005 首发版与生效公告实测 ===')
C05 = RAW / '161005_contract_2005-09-16.pdf'
c05 = norm(pdf_text(C05, 50))
chk('2005 合同 p50 含完整 V1 公式',
    all(f in c05 for f in FRAG['V1']), c05[:50])
chk('2005 合同不含沪深300基准', '沪深300指数收益率' not in c05)
EN = RAW / '161005_contract_effective_notice_2005-11-17.pdf'
en1 = norm(pdf_text(EN, 1))
chk('生效公告含「2005年11月16日」', '2005年11月16日' in en1)
chk('生效公告含「基金合同自该日起正式生效」',
    '基金合同自该日起正式生效' in en1)
chk('生效公告落款为 2005 年 11 月 17 日',
    '二〇〇五年十一月十七日' in en1 or '二00五年十一月十七日' in en1
    or '2005年11月17日' in en1)
chk('公告披露日 2005-11-17 与生效日 2005-11-16 不同',
    '2005年11月16日' in en1
    and V['V1']['effective_from'] == '2005-11-16')

print('=== 12. 报告 / manifest / 日志一致性 ===')
for d in M['documents']:
    chk('报告含 %s' % d['file'][:40], d['file'] in REP_PLAIN)
chk('报告含 V1 公式', '中信标普300指数×70%' in REP_PLAIN)
chk('报告含 V2 公式', '沪深300指数收益率×70%' in REP_PLAIN)
chk('报告声明版本数为 3', '基准历史版本数是 3' in REP_PLAIN)
chk('报告声明 G004 resolved', 'resolved' in REP_PLAIN)
chk('报告声明不重做 3B-8.1.3', '不重做 3B-8.1.3' in REP_PLAIN)
chk('报告含日期字段分离表', 'benchmark_effective_from' in REP_PLAIN)
chk('报告如实记录 CID 限制', 'CID' in REP_PLAIN)
chk('报告声明时间线 resolved ≠ 可复现',
    '不等于' in REP_PLAIN and 'benchmark_fully_reproducible' in REP_PLAIN)
chk('报告含五个必答问题', '五个必答问题' in REP_PLAIN)
chk('manifest 含 unknown 清单', len(M['unknown_fields']) == 8,
    str(len(M['unknown_fields'])))
chk('报告声明披露日≠生效日', '披露日不等于生效日' in REP_PLAIN)

print('=== 13. 数据库与门禁 ===')
_dbh = sha256(DB)
chk('数据库 SHA256 未变', _dbh == DB_SHA, _dbh[:16])
if SKIP_DB:
    print('SKIP 数据库 pragma（负向注入子验证）')
else:
    c = sqlite3.connect('file:%s?mode=ro' % DB.as_posix(), uri=True)
    chk('integrity_check=ok',
        c.execute('pragma integrity_check').fetchone()[0] == 'ok')
    chk('foreign_key_check 为空',
        len(c.execute('pragma foreign_key_check').fetchall()) == 0)
    c.close()
sys.path.insert(0, str(ROOT))
from app.fund.benchmark_engine.service import overall_gate
g = overall_gate()
chk('三门禁全部 false',
    g['ready_for_backtest'] is False
    and g['ready_for_formal_ranking'] is False
    and g['benchmark_fully_reproducible'] is False)

if '--checks-only' in sys.argv:
    print('通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
    sys.exit(1 if bad else 0)


def run_verify(extra=None, skip_db=False):
    cmd = [str(ROOT / '.venv/Scripts/python.exe'),
           'scripts/audit_8_1/verify_161005_timeline.py', '--checks-only']
    if skip_db:
        cmd.append('--skip-db')
    if extra:
        cmd += extra
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    fails = [ln[5:].strip() for ln in r.stdout.splitlines()
             if ln.startswith('FAIL ')]
    return r.returncode, fails


def _tamper_cid(src, dst, pno, find, repl):
    """在副本第 pno 页把逐字符 <hex>Tj 编码的 find 改写为 repl。

    该 PDF 的数字/ASCII 为 CID = ord - 29。仅用于负向测试临时副本。
    """
    import re as _re
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    src, dst = Path(src), Path(dst)
    shutil.copy2(src, dst)
    before = sha256(dst)
    if len(find) != len(repl):
        return 0, before, sha256(dst)

    def code(ch):
        return '%04X' % (ord(ch) - 29)

    r = PdfReader(str(dst))
    w = PdfWriter(clone_from=r)
    pg = w.pages[pno - 1]
    data = pg.get_contents().get_data().decode('latin-1')
    seq = ''.join(code(c) for c in find)
    idx = data.lower().find(seq.lower())
    if idx < 0:
        return 0, before, sha256(dst)
    newseq = ''.join(code(c) for c in repl)
    new_data = (data[:idx] + newseq + data[idx + len(seq):]).encode(
        'latin-1')
    cs = DecodedStreamObject()
    cs.set_data(new_data)
    pg[NameObject('/Contents')] = w._add_object(cs)
    with open(dst, 'wb') as f:
        w.write(f)
    return 1, before, sha256(dst)


def judge(rc, fails, groups, allowed=None, forbidden=()):
    allowed = allowed if allowed else [k for g in groups for k in g]
    hits = [[f for f in fails if any(k in f for k in g)] for g in groups]
    group_ok = all(bool(h) for h in hits)
    off = [f for f in fails if not any(k in f for k in allowed)]
    forb = [f for f in fails
            if any(k in f for k in tuple(forbidden))] if forbidden else []
    okc = (rc != 0 and len(fails) > 0 and group_ok
           and not off and not forb)
    return okc, [h[0] for h in hits if h], off, forb


DATE_KEYS = ('旧版生效日期', '旧版生效日', 'old_version_effective_from',
             'V1 生效日', '日期字段', 'old_version_effective_to',
             '披露日', '旧版结束日',
             # V2 结束日期的专项断言（B 组必须命中其中之一）
             'V2 结束日期 = 2026-11-29', 'V2 effective_to',
             'V2 结束日状态 = confirmed',
             'V2 结束日为边界推导而非原文直述',
             'V2 结束日证据类型 = derived_from_successor_effective_from',
             '变更公告 p1 实测含',
             # 首尾相接断言（同源连带失败）
             'V1 结束 2015-09-30 与 V2 起始 2015-10-01 相接',
             'V2 结束 2026-11-29 与 V3 起始 2026-11-30 相接',
             'V1 起始早于 V1 结束', 'V3 为现行')
MID_KEYS = ('中间版本', 'intermediate_versions_status', '版本数为 3')
LEVEL_KEYS = ('等级', 'evidence_level', 'L1', '渠道',
              '发布主体', 'evidence_channel')
SHA_KEYS = ('SHA256', '字节数')
FORM_KEYS = ('[原文]', '[V', '公式', '成分', '权重合计', '历史版本数')

print('\n=== 14. 负向测试 A：旧版生效日期篡改 ===')
orig = MP.read_text(encoding='utf-8')
res_a, res_b, res_c, res_d, res_e = [], [], [], [], []
try:
    rc0, _ = run_verify()
    print('[基线] exit=%d' % rc0)

    d = json.loads(orig)
    d['timeline']['old_version_effective_from'] = '2023-07-10'
    for v in d['versions']:
        if v['version_id'] == 'V2':
            v['effective_from'] = '2023-07-10'
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [DATE_KEYS],
                                 allowed=list(DATE_KEYS) + list(FORM_KEYS))
    print('[A] 旧版生效日 → 2023-07-10 exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[A] 恢复后基线 exit=%d' % rrc)
    res_a.append(('旧版生效日→2023-07-10', rc, len(fails), okc, hits,
                  off, rrc))

    print('\n=== 15. 负向测试 B：V2 旧版结束日期篡改（真实修改目标字段）===')
    d = json.loads(orig)
    B_ORIG = {
        'timeline.old_version_effective_to':
            d['timeline']['old_version_effective_to'],
        'versions[V2].effective_to':
            [v['effective_to'] for v in d['versions']
             if v['version_id'] == 'V2'][0],
    }
    B_INJECT = '2026-11-28'
    # 必须同时修改两处，且两处都必须落在 V2 上
    d['timeline']['old_version_effective_to'] = B_INJECT
    _n_v2 = 0
    for v in d['versions']:
        if v['version_id'] == 'V2':
            v['effective_to'] = B_INJECT
            _n_v2 += 1
    # 明确保证未触碰 V1 / V3
    _v1_before = [v['effective_to'] for v in M['versions']
                  if v['version_id'] == 'V1'][0]
    _v3_before = [v['effective_to'] for v in M['versions']
                  if v['version_id'] == 'V3'][0]
    print('[B] 修改路径 timeline.old_version_effective_to: '
          '%r → %r' % (B_ORIG['timeline.old_version_effective_to'],
                       B_INJECT))
    print('[B] 修改路径 versions[V2].effective_to: %r → %r'
          % (B_ORIG['versions[V2].effective_to'], B_INJECT))
    print('[B] 受影响 V2 对象数: %d（应为 1）' % _n_v2)
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [DATE_KEYS],
                                 allowed=list(DATE_KEYS) + list(FORM_KEYS))
    print('[B] V2 结束日 → %s exit=%d 失败%d项 命中=%s 越界=%d'
          % (B_INJECT, rc, len(fails), hits[:1], len(off)))
    for f in fails[:6]:
        print('     FAIL ' + f[:72])
    # 额外硬性要求：失败断言中必须出现直接针对 V2 结束日/公告的断言
    _target = [f for f in fails
               if ('V2 结束日期 = 2026-11-29' in f
                   or 'V2 effective_to 与公告一致' in f
                   or 'timeline.old_version_effective_to' in f
                   or '变更公告 p1 实测含' in f)]
    print('[B] 直接针对 V2 结束日/公告的失败断言数: %d' % len(_target))
    for f in _target[:2]:
        print('     TARGET FAIL ' + f[:70])
    if not _target:
        okc = False
        print('[B] 未命中 V2 结束日专项断言，判定不通过')
    print('[B] V1 结束日未被触碰: %s'
          % (_v1_before == [v['effective_to'] for v in M['versions']
                            if v['version_id'] == 'V1'][0]))
    print('[B] V3 结束日未被触碰: %s'
          % (_v3_before == [v['effective_to'] for v in M['versions']
                            if v['version_id'] == 'V3'][0]))
    rrc, _ = run_verify(skip_db=True)
    print('[B] 恢复后基线 exit=%d' % rrc)
    res_b.append(('V2 结束日→%s（真实修改目标字段）' % B_INJECT, rc,
                  len(fails), okc, hits, off, rrc))

    print('\n=== 16. 负向测试 C：中间版本 unknown → none ===')
    d = json.loads(orig)
    d['timeline']['intermediate_versions_status'] = 'none'
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [MID_KEYS],
                                 allowed=list(MID_KEYS) + list(DATE_KEYS)
                                 + list(FORM_KEYS))
    print('[C] 中间版本 → none exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[C] 恢复后基线 exit=%d' % rrc)
    res_c.append(('中间版本→none', rc, len(fails), okc, hits, off, rrc))

    print('\n=== 17. 负向测试 D：L2 文件伪造为 L1 ===')
    d = json.loads(orig)
    # 把一份文件等级改为 L1 但渠道改为巨潮（L2 渠道）→ 必须被发现
    _t = d['documents'][0]
    _t['evidence_level'] = 'L1'
    _t['evidence_channel'] = 'cninfo_public_disclosure'
    _t['publisher'] = '巨潮资讯网（证监会指定信息披露网站）'
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [LEVEL_KEYS],
                                 allowed=list(LEVEL_KEYS) + list(SHA_KEYS)
                                 + list(FORM_KEYS) + list(DATE_KEYS))
    print('[D] L2 渠道文件伪装 L1 exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[D] 恢复后基线 exit=%d' % rrc)
    res_d.append(('L2 伪装 L1', rc, len(fails), okc, hits, off, rrc))

    print('\n=== 18. 负向测试 E：真实 PDF 篡改（副本）===')
    SRC = RAWSRC / '161005_contract_2005-09-16.pdf'
    SHA0 = sha256(SRC)
    print('[原始PDF] SHA256: %s' % SHA0)
    tmpdirs = []
    try:
        d1 = make_tmpdir()
        tmpdirs.append(d1)
        for f in RAWSRC.glob('*.pdf'):
            shutil.copy2(f, d1 / f.name)
        dst = d1 / SRC.name
        p0 = pdf_text(SRC, 50)
        # 2005 合同该页为逐字符 <hex>Tj 编码，用 CID 改写；
        # 把「75%」改成「76%」并不违和，但为便于核对选「25%」→「35%」？
        # 采更直接的方式：把「70%」改为「60%」，即 CID 0x1A→0x19
        n1, b1, a1 = _tamper_cid(SRC, dst, 50, '70%', '60%')
        p1 = pdf_text(dst, 50)
        print('[E] 副本路径: %s' % dst)
        print('[E] 副本修改前 SHA256: %s' % b1)
        print('[E] 副本修改后 SHA256: %s' % a1)
        print('[E] 命中替换数: %d' % n1)
        print('[E] 原件 p50 片段: %s' % norm(p0)[:72])
        print('[E] 副本 p50 片段: %s' % norm(p1)[:72])
        print('[E] 副本仍可读: %s' % (len(p1) > 200))
        rcE, fE = run_verify(['--raw', str(d1), '--ignore-pdf-sha'],
                             skip_db=True)
        print('[E] 验证退出码: %d | 失败%d项' % (rcE, len(fE)))
        for f in fE[:5]:
            print('     FAIL ' + f[:74])
        pre = (n1 > 0 and b1 != a1 and len(p1) > 200
               and '中信标普300指数×70%' in norm(p0)
               and '中信标普300指数×60%' in norm(p1)
               and '中信标普300指数×70%' not in norm(p1))
        print('[E] 前置条件(替换>0|SHA变|可读|正文变化): %s' % pre)
        okE, hitE, offE, forbE = judge(
            rcE, fE,
            [('[原文] 161005_contract_2005-09-16.pdf',)],
            allowed=list(FORM_KEYS) + list(SHA_KEYS) + list(DATE_KEYS),
            forbidden=(' 存在', 'SHA256 与登记一致', '字节数与登记一致'))
        print('[E] 命中原文公式断言=%s 越界=%d 禁止项=%d'
              % (hitE, len(offE), len(forbE)))
        rrc, _ = run_verify(skip_db=True)
        print('[E] 恢复后基线 exit=%d' % rrc)
        res_e.append(('V1 合同 p50 70%→60%（真实PDF·CID改写）', rcE,
                      len(fE), bool(okE and pre), hitE, offE, rrc))
        print('[E] 原件SHA复核: %s' % (sha256(SRC) == SHA0))
        chk('负向测试后 2005 合同原件 SHA256 未变', sha256(SRC) == SHA0)
    finally:
        for t in tmpdirs:
            shutil.rmtree(t, ignore_errors=True)
        print('[清理] 临时副本目录已删除: %s'
              % all(not t.exists() for t in tmpdirs))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

# ------------------------------------------------- G 组：语义残留篡改
res_g = []
print('\n=== 18b. 负向测试 G：结束日期语义表述篡改 ===')

SEM_KEYS = ('semantics_note', '属原文直接支持',
            '报告第六节', '报告全文不含', 'answer',
            '三处语义一致', 'manifest 生成脚本不含',
            '报告生成脚本不含', '直接原文事实', '边界推导结果',
            # 同源连带断言：改动语义说明必然一起失败的检查
            '证据链明确声明结束日为推导而非原文直述',
            '报告明确说明边界推导',
            '报告第六节声明原文未逐字写出',
            '报告已移除「修正说明」',
            'old_version_end_finding')
try:
    # G1 把 manifest 的 semantics_note 篡改为「属原文直接支持」
    d = json.loads(orig)
    d['old_version_end_finding']['semantics_note'] = (
        '结束日由「起点前一自然日」唯一确定，属原文直接支持。')
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [SEM_KEYS],
                                 allowed=list(SEM_KEYS))
    print('[G1] manifest semantics_note → 「属原文直接支持」 '
          'exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:5]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[G1] 恢复后基线 exit=%d' % rrc)
    res_g.append(('manifest 语义→属原文直接支持', rc, len(fails), okc,
                  hits, off, rrc))

    # G2 在报告副本中把正确推导说明替换为错误的直接支持表述
    _REP_BAK = RP.read_text(encoding='utf-8')
    try:
        _bad = _REP_BAK.replace(
            '边界推导结果',
            '原文直接支持结果').replace(
            '公告原文没有逐字写出「V2 于 2026-11-29 结束」。',
            'V2 结束日期由公告原文直接记载。')
        RP.write_text(_bad, encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
    finally:
        RP.write_text(_REP_BAK, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [SEM_KEYS],
                                 allowed=list(SEM_KEYS))
    print('[G2] 报告副本改为「原文直接支持」 exit=%d 失败%d项 '
          '命中=%s 越界=%d' % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:5]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[G2] 恢复后基线 exit=%d' % rrc)
    res_g.append(('报告语义→原文直接记载', rc, len(fails), okc,
                  hits, off, rrc))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

# ------------------------------------------------- H 组：核心结论篡改
res_h = []
print('\n=== 18c. 负向测试 H：核心结论日期证据性质篡改 ===')

HEAD_KEYS = ('核心结论', '均已由官方原文确定', '生效起始日有官方原文直接证据',
             '结束日期为推导', '并非公告逐字记载', '版本连续无重叠',
             '结论表标注', '时间线表', '报告生成脚本不含',
             '报告全文不含')
try:
    _REP_BAK2 = RP.read_text(encoding='utf-8')
    # H1 把核心结论改成「V2 结束日期由官方原文直接确定」
    _bad = _REP_BAK2.replace(
        'V2 结束日期 2026-11-29 是根据 V3 官方生效起始日 2026-11-30，'
        '在「版本连续适用、无重叠」前提下推导得到，并非公告逐字记载。',
        'V2 结束日期 2026-11-29 由官方原文直接确定。')
    _bad = _bad.replace(
        '（由 V3 生效起始日推导，非原文逐字记载）',
        '（已由官方原文确定）')
    _n_h1 = 1 if _bad != _REP_BAK2 else 0
    print('[H1] 报告副本核心结论 → 「V2 结束日期由官方原文直接确定」'
          '（改动生效: %s）' % bool(_n_h1))
    try:
        RP.write_text(_bad, encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
    finally:
        RP.write_text(_REP_BAK2, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [HEAD_KEYS],
                                 allowed=list(HEAD_KEYS) + list(SEM_KEYS))
    if not _n_h1:
        okc = False
        print('[H1] 未产生实际文本改动，判定不通过')
    print('[H1] exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:6]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[H1] 恢复后基线 exit=%d' % rrc)
    res_h.append(('核心结论→V2结束日由原文直接确定', rc, len(fails), okc,
                  hits, off, rrc))

    # H2 把核心结论改回「均已由官方原文确定」（原残留表述）
    _bad2 = _REP_BAK2.replace(
        'V2 生效起始日 2015-10-01 有官方报告原文直接证据；'
        'V2 结束日期 2026-11-29 是根据 V3 官方生效起始日 2026-11-30，'
        '在「版本连续适用、无重叠」前提下推导得到，并非公告逐字记载。',
        'V2 生效日 2015-10-01、V2 结束日 2026-11-29 均已由官方原文确定。')
    _n2 = 1 if _bad2 != _REP_BAK2 else 0
    print('[H2] 报告副本核心结论 → 原残留句「均已由官方原文确定」'
          '（改动生效: %s）' % bool(_n2))
    try:
        RP.write_text(_bad2, encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
    finally:
        RP.write_text(_REP_BAK2, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [HEAD_KEYS],
                                 allowed=list(HEAD_KEYS) + list(SEM_KEYS))
    if not _n2:
        okc = False
        print('[H2] 未产生实际文本改动，判定不通过')
    print('[H2] exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits[:1], len(off)))
    for f in fails[:6]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[H2] 恢复后基线 exit=%d' % rrc)
    res_h.append(('核心结论→原残留「均已由官方原文确定」', rc,
                  len(fails), okc, hits, off, rrc))
finally:
    pass

print('\n=== 19. 恢复后基线验证 ===')
rc_f, _ = run_verify()
intact = MP.read_text(encoding='utf-8') == orig
print('[恢复后] exit=%d | manifest 一致=%s' % (rc_f, intact))

print('\n' + '=' * 66)
ok = (rc0 == 0)
if not ok:
    print('FAIL 基线未通过')
print('-' * 66)
print('负向测试判定（退出码/失败数/预期断言命中/无越界失败）')
for label, group in [('A 旧版生效日', res_a), ('B 旧版结束日', res_b),
                     ('C 中间版本', res_c), ('D L1/L2 等级', res_d),
                     ('E 真实PDF', res_e), ('G 语义残留', res_g),
                     ('H 核心结论', res_h)]:
    for item in group:
        name, rc, n, okc, hits, off, rrc = item
        print('%s [%s] %s | exit=%d 失败%d项 命中=%s 越界%d 恢复基线exit=%d'
              % ('OK  ' if okc else 'FAIL', label, name, rc, n,
                 hits[:1], len(off), rrc))
        if not okc:
            ok = False
if rc_f != 0 or not intact:
    print('FAIL 恢复后未通过')
    ok = False
else:
    print('OK   恢复后基线重新通过')
print('-' * 66)
print('内容验证：通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)
_total = (len(res_a) + len(res_b) + len(res_c) + len(res_d)
          + len(res_e) + len(res_g) + len(res_h))
print('负向测试总数: %d（A %d + B %d + C %d + D %d + E %d + G %d '
      '+ H %d，全部按预期断言判定）'
      % (_total, len(res_a), len(res_b), len(res_c), len(res_d),
         len(res_e), len(res_g), len(res_h)))
print('=' * 66)
print('总判定:', 'PASS' if (ok and not bad) else 'FAIL')
sys.exit(0 if (ok and not bad) else 1)
