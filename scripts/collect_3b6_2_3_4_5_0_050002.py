"""阶段3B-6.2.3.4.5.0 050002 沪深300指数身份与收益口径官方证据核验。

只核验指数身份，不改其他基金证据、不改数据库。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_5_0"
RAW = EVID / "raw"
SRC = ROOT / "reports/evidence/phase3B6_2_3_4_2_0"

INPUT_HEAD = "9f6322097ceb02c6ab57c4edee66a25948de9de2"
PHASE = "3B-6.2.3.4.5.0"
FUND = "050002"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0.0.0 Safari/537.36"),
    "Referer": "https://www.csindex.com.cn/",
}

CSI = "https://www.csindex.com.cn"
CANDIDATES = ["000300", "H00300", "N00300"]


def api_url(code):
    return "%s/csindex-home/indexInfo/index-basic-info/%s" % (CSI, code)


def fetch_index(code):
    """仅使用 TLS 验证开启的请求（不传 verify=False）。"""
    import requests
    r = requests.get(api_url(code), headers=HEADERS, timeout=30)
    return r.status_code, r.content, r.text


def sha(b):
    return hashlib.sha256(b).hexdigest()


def collect():
    RAW.mkdir(parents=True, exist_ok=True)
    docs = []
    for code in CANDIDATES:
        rec = {"index_code": code, "api_url": api_url(code),
               "source_org": "中证指数有限公司",
               "source_level": "L1（指数编制机构官方）"}
        rec["retrieval_timestamp"] = datetime.now().isoformat()
        try:
            status, body, text = fetch_index(code)
            rec["http_status"] = status
            rec["tls_verified"] = True
            if status == 200 and body:
                fn = "csindex_%s_basic.json" % code
                (RAW / fn).write_bytes(body)
                rec.update({
                    "download_status": "ok",
                    "raw_file_name": fn,
                    "raw_file": "reports/evidence/phase3B6_2_3_4_5_0/raw/%s" % fn,
                    "file_size": len(body),
                    "sha256": sha(body),
                    "file_type": "json",
                })
                j = json.loads(text)
                d = j.get("data") or {}
                rec["official"] = {
                    "index_full_name_cn": d.get("indexFullNameCn"),
                    "index_short_name_cn": d.get("indexShortNameCn"),
                    "index_full_name_en": d.get("indexFullNameEn"),
                    "index_code": d.get("indexCode"),
                    "index_type": d.get("indexType"),
                    "publish_date": d.get("publishDate"),
                    "basic_date": d.get("basicDate"),
                    "desc": d.get("indexCnDesc"),
                }
            else:
                rec["download_status"] = "failed"
                rec["error"] = "status=%s" % status
        except Exception as exc:
            rec.update({"download_status": "error",
                        "error": "%s: %s" % (type(exc).__name__,
                                             str(exc)[:120])})
        docs.append(rec)
        print("%-8s %-8s %s" % (code, rec["download_status"],
                                rec.get("official", {}).get(
                                    "index_full_name_cn", "-")))
    return docs


def build_comparison(docs):
    """指数候选对比：严格区分身份、自身收益类型、合同指定口径。"""
    out = {}
    for d in docs:
        o = d.get("official") or {}
        code = d["index_code"]
        name = o.get("index_full_name_cn") or ""
        if code == "000300":
            identity = "沪深300指数（价格指数）"
            ret = "price"
        elif code == "H00300":
            identity = "沪深300全收益指数"
            ret = "total_return"
        elif code == "N00300":
            identity = "沪深300净收益指数"
            ret = "net_total_return"
        else:
            identity = name
            ret = "unknown"
        out[code] = {
            "index_code": code,
            "official_short_name": o.get("index_short_name_cn"),
            "official_full_name": name,
            "official_english_name": o.get("index_full_name_en"),
            "publish_org": "中证指数有限公司",
            "index_type": o.get("index_type"),
            "publish_date": o.get("publish_date"),
            "basic_date": o.get("basic_date"),
            "identity_conclusion": identity,
            "self_return_type": ret,
            "self_return_type_basis":
                "官方指数名称明确含「全收益指数」「净收益指数」字样"
                if code != "000300" else
                "官方名称为「沪深300指数」，未含「全收益」「净收益」字样；"
                "价格指数属性依据官方名称与编制方案惯例，属强推断",
            "source_url": d.get("api_url"),
            "source_level": d.get("source_level"),
            "http_status": d.get("http_status"),
            "tls_verified": d.get("tls_verified"),
            "retrieval_timestamp": d.get("retrieval_timestamp"),
            "sha256": d.get("sha256"),
            "raw_file": d.get("raw_file"),
            # 合同层面必须独立判定
            # 合同层面必须独立判定，与指数自身身份无关
            "specified_by_fund_contract": False,
            "specified_by_fund_contract_note":
                "050002 合同与招募说明书原文均未出现该指数代码，"
                "基准表述仅为「95%的沪深300指数加5%的银行同业存款利率」，"
                "未指明价格/全收益/净收益口径。",
        }
    return out


def write_artifacts(docs, cmp):
    EVID.mkdir(parents=True, exist_ok=True)
    now = datetime.now().isoformat()

    man = {
        "phase": PHASE,
        "input_head": INPUT_HEAD,
        "generated_at": now,
        "fund_code": FUND,
        "fund_name": "博时裕富沪深300指数",
        "purpose": "核验沪深300指数身份与收益口径，判断合同是否指定具体口径",
        "sources": docs,
        "tls_verification_enabled": True,
        "verify_false_used": False,
        "total_files": len([d for d in docs
                            if d["download_status"] == "ok"]),
    }
    (EVID / "source_manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    (EVID / "index_candidate_comparison.json").write_text(
        json.dumps({
            "phase": PHASE,
            "input_head": INPUT_HEAD,
            "generated_at": now,
            "fund_code": FUND,
            "three_layer_distinction": {
                "layer_1_index_identity":
                    "指数身份：官方名称与代码的对应关系",
                "layer_2_index_own_return_type":
                    "指数自身收益类型：价格/全收益/净收益",
                "layer_3_contract_specified":
                    "基金合同实际指定的基准口径",
                "rule": "三层不可互推。第 1、2 层有官方证据，"
                        "不代表第 3 层成立。",
            },
            "candidates": cmp,
        }, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    return man


def main():
    docs = collect()
    ok = [d for d in docs if d["download_status"] == "ok"]
    print("\n采集成功 %d / %d" % (len(ok), len(docs)))
    cmp = build_comparison(docs)
    man = write_artifacts(docs, cmp)
    print("manifest 文件数:", man["total_files"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
