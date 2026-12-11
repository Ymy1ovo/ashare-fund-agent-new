"""只读低频抓取层（3B-9.9）。

- 每个基金每次运行默认只发 1 个 GET 请求；无自动重试。
- 超时/异常/非 200 全部如实记录，不放大请求。
- transport 可注入，便于测试使用假传输层；默认使用 urllib 标准库。
"""
from __future__ import annotations

import hashlib
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

DEFAULT_TIMEOUT_SECONDS = 30
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/80.0.3987.149 Safari/537.36"
)

# 与项目现有 akshare 依赖消费的同一公开端点（见 3B-9.8 能力盘点）
PINGZHONG_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
MONEY_LSJZ_URL = "https://api.fund.eastmoney.com/f10/lsjz"


@dataclass
class FetchResult:
    fund_code: str
    source_name: str
    request_url: str
    request_method: str = "GET"
    request_started_at_utc: str = ""
    request_finished_at_utc: str = ""
    request_status: str = "unknown"  # ok | http_error | url_error | timeout | exception
    http_status: int | None = None
    response_content_type: str = ""
    response_bytes: bytes = b""
    response_sha256: str = ""
    error_type: str = ""
    error_message: str = ""

    @property
    def ok(self) -> bool:
        return self.request_status == "ok" and self.http_status == 200


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_request(fund_code: str, nav_type: str) -> tuple[str, dict]:
    """构造单次请求的 URL 与 headers（公开、无鉴权参数）。"""
    if nav_type == "money_yield":
        url = MONEY_LSJZ_URL
        params = (
            f"?fundCode={fund_code}&pageIndex=1&pageSize=20"
            f"&startDate=&endDate=&_={int(time.time() * 1000)}"
        )
        headers = {
            "User-Agent": USER_AGENT,
            "Referer": f"https://fundf10.eastmoney.com/jjjz_{fund_code}.html",
        }
        return url + params, headers
    url = PINGZHONG_URL.format(code=fund_code)
    return url, {"User-Agent": USER_AGENT}


def fetch_once(fund_code: str, nav_type: str, source_name: str,
               transport=None, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> FetchResult:
    """执行一次抓取。transport 为可调用对象(url, headers, timeout)->响应体，供测试注入。"""
    url, headers = build_request(fund_code, nav_type)
    res = FetchResult(fund_code=fund_code, source_name=source_name, request_url=url)
    res.request_started_at_utc = _utcnow()
    try:
        if transport is not None:
            body, http_status, content_type = transport(url, headers, timeout)
        else:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                http_status = resp.status
                content_type = resp.headers.get("Content-Type", "")
        res.request_finished_at_utc = _utcnow()
        res.response_bytes = body
        res.http_status = http_status
        res.response_content_type = content_type
        res.response_sha256 = hashlib.sha256(body).hexdigest()
        res.request_status = "ok" if http_status == 200 else "http_error"
        if http_status != 200:
            res.error_type = "http_error"
            res.error_message = f"HTTP {http_status}"
    except TimeoutError:
        res.request_finished_at_utc = _utcnow()
        res.request_status = "timeout"
        res.error_type = "timeout"
        res.error_message = f"timeout after {timeout}s"
    except urllib.error.HTTPError as e:
        res.request_finished_at_utc = _utcnow()
        res.request_status = "http_error"
        res.http_status = getattr(e, "code", None)
        res.error_type = "http_error"
        res.error_message = f"HTTP {getattr(e, 'code', '?')}"
    except urllib.error.URLError as e:
        res.request_finished_at_utc = _utcnow()
        res.request_status = "url_error"
        res.error_type = "url_error"
        res.error_message = str(getattr(e, "reason", e))[:300]
    except Exception as e:  # noqa: BLE001 - 必须记录未知异常而非崩溃整批
        if not res.request_finished_at_utc:
            res.request_finished_at_utc = _utcnow()
        res.request_status = "exception"
        res.error_type = type(e).__name__
        res.error_message = str(e)[:300]
    return res
