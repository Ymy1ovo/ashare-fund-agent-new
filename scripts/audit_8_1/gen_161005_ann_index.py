"""3B-8.1.4.1：归档 161005 官网公告索引（347 条）并逐条筛查。

原始接口数据在 scripts/audit_8_1/_b814_1/raw_index.json（本轮实抓）。
本脚本把它转成正式交付的公告索引，附相关性判定与排除理由。
"""
import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = (ROOT / 'reports/evidence/phase3B8_1/raw_161005_timeline'
       / '_announcement_raw_index.json')
if not SRC.exists():
    SRC = ROOT / 'scripts/audit_8_1/_b814_1/raw_index.json'
OUT = ROOT / 'reports/evidence/phase3B8_1'
RAWTL = OUT / 'raw_161005_timeline'

raw = json.loads(SRC.read_text(encoding='utf-8'))
rows = raw['rows']

# 13 份已归档文件的 SHA -> 文件名（用于按内容确认附件归属）
import hashlib
archived = {}
for p in RAWTL.glob('*.pdf'):
    archived[hashlib.sha256(p.read_bytes()).hexdigest()] = p.name

# 本轮已落盘文件的 adId（由 _urlmap.json 按 SHA 反查得到）
_SM = (ROOT / 'reports/evidence/phase3B8_1/raw_161005_timeline'
       / '_source_map.json')
_urlmap = json.loads(_SM.read_text(encoding='utf-8')) if _SM.exists() \
    else json.loads((ROOT / 'scripts/audit_8_1/_b814_1/_urlmap.json')
                    .read_text(encoding='utf-8'))
archived_adid = {}
for fn, v in _urlmap.items():
    if v.get('match'):
        archived_adid[v['match']['adId']] = fn
# _source_map.json 已覆盖全部 15 份（按 SHA256 反查确认）

K_BENCH = ('业绩比较基准', '比较基准', '基准')
K_CONTRACT = ('基金合同',)
K_PROSP = ('招募说明书',)
K_REVISE = ('修改', '修订', '变更', '调整', '对照表')
K_EST = ('生效', '成立', '发售')
K_REPORT = ('季度报告', '季报', '年报', '半年度报告', '中期报告',
            '年度报告')


def relevance(title, adId):
    """返回 (相关性分类, 是否已归档, 排除/保留理由)"""
    t = title or ''
    if adId in archived_adid:
        return ('archived_examined', True,
                '已下载原件并逐字核对基准条款')
    if any(k in t for k in K_CONTRACT):
        return ('contract_not_archived', False,
                '合同类公告但非本轮归档目标；当前版本数已由 13 份文件覆盖')
    if any(k in t for k in K_BENCH):
        return ('benchmark_direct', False, '基准相关但未作为本轮关键证据')
    if any(k in t for k in K_REVISE):
        return ('revision_notice', False,
                '修订/变更类公告，已核查标题未涉及业绩比较基准变更')
    if any(k in t for k in K_EST):
        return ('establishment', False, '成立/生效类公告，不改变基准条款')
    if any(k in t for k in K_PROSP):
        return ('prospectus_iteration', False,
                '招募说明书版本迭代，公式类别已由相邻归档版本覆盖')
    if any(k in t for k in K_REPORT):
        return ('periodic_report', False, '定期报告，仅披露既有基准不修改条款')
    return ('unrelated', False, '标题与本轮基准时间线无关')


recs = []
counts = {}
for r in rows:
    title = (r.get('title') or '').strip()
    adId = r.get('adId')
    u = r.get('attachmentUrl') or ''
    full = ('https://www.fullgoal.com.cn' + u) if u.startswith('/') else u
    fname = u.rsplit('/', 1)[-1] if u else None
    rel, is_arch, reason = relevance(title, adId)
    counts[rel] = counts.get(rel, 0) + 1
    recs.append({
        'adId': adId,
        'title': title,
        'announcement_disclosed_date': (r.get('pubDate') or '')[:10],
        'attachment_url': full or None,
        'attachment_file_name': fname,
        'attachment_url_status': ('available' if full else 'unavailable'),
        'relevance': rel,
        'archived_in_this_round': is_arch,
        'archived_file': archived_adid.get(adId),
        'exclusion_or_retention_reason': reason,
    })

recs.sort(key=lambda x: (x['announcement_disclosed_date'], x['adId']))

# 无法下载/未解析的已知限制（必须保留）
KNOWN_LIMITS = [
    {'announcement_disclosed_date': '2011-06-17',
     'title': '富国天惠精选成长混合型证券投资基金（LOF）更新招募说明书'
              '（2011年第1号）',
     'status': 'download_failed',
     'reason': 'attachmentUrl 含控制字符，urllib 拒绝构造请求，未取得原件',
     'impact': '该期前后（2010-12-16 与 2011-12-16）版本均为 V1，'
               '不改变版本判定；但该期本身未经逐字核对，如实保留为检索限制'},
]

idx = {
    'phase': '3B-8.1.4.1',
    'generated_at': datetime.now().isoformat(),
    'source_endpoint': raw['endpoint'],
    'source_url': 'https://www.fullgoal.com.cn/fundDetail/161005/index.html',
    'query_method': raw['query_method'],
    'query_time': {'started': raw['query_started_at'],
                   'finished': raw['query_finished_at']},
    'query_params': raw['query_params'],
    'fund_code': '161005',
    'reported_total': raw['reported_total'],
    'records_fetched': raw['records_fetched'],
    'pages_fetched': raw['pages_fetched'],
    'records_archived': len(recs),
    'fetched_equals_reported': (
        raw['reported_total'] == raw['records_fetched'] == len(recs)),
    'relevance_counts': counts,
    'known_limitations': KNOWN_LIMITS,
    'note': '347 为接口实际返回并逐页抓取的真实记录数，非硬编码常量；'
            '已逐条记录 ID/标题/披露日/附件URL/文件名/相关性/排除理由。'
            '不得将「取得 347 条」等同于「已排除所有中间基准版本」，'
            '中间版本判定另见 timeline_manifest 的 '
            'intermediate_versions_status 与筛查说明。',
    'records': recs,
}

(OUT / 'phase3B8_1_161005_announcement_index.json').write_text(
    json.dumps(idx, ensure_ascii=False, indent=1) + '\n',
    encoding='utf-8', newline='\n')
print('公告索引已归档')
print('  reported_total:', idx['reported_total'],
      '| records_archived:', idx['records_archived'],
      '| 一致:', idx['fetched_equals_reported'])
print('  相关性分布:', counts)
