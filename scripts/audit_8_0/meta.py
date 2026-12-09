"""本轮元数据的唯一来源。

统一 generation_id 与 generated_at：五份报告、facts、manifest
必须共用**同一个**时间戳，因此由本模块统一落盘到 .generation.json，
其余脚本只读不写。

重置方式：设置环境变量 NEW_GENERATION=1 后首次 import。
"""
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GIT = r'D:\software\Git\Git\cmd\git.exe'
GEN_FILE = Path(__file__).resolve().parent / '.generation.json'

PHASE = '3B-8.0.1.1.4'

# 历史溯源（说明数据来源，**不是**本轮输入 HEAD）
SOURCE_PHASE_440 = '3B-6.2.3.4.4.0.1'
SOURCE_PHASE_420 = '3B-6.2.3.4.2.0'


def git(*args) -> str:
    return subprocess.run([GIT] + list(args), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def _create_generation() -> dict:
    from datetime import datetime
    return {
        'generation_id': PHASE,
        'generated_at': datetime.now().isoformat(),
        'input_head': git('rev-parse', 'HEAD'),
    }


_CACHE = None


def generation() -> dict:
    """读取（或首次创建）本轮生成记录。

    进程内缓存：一旦读取，后续调用不再落盘，避免清理后又被重建。
    """
    global _CACHE
    if os.environ.get('NEW_GENERATION') == '1':
        _CACHE = _create_generation()
        GEN_FILE.write_text(
            json.dumps(_CACHE, ensure_ascii=False, indent=1) + '\n',
            encoding='utf-8', newline='\n')
        os.environ.pop('NEW_GENERATION', None)
        return _CACHE
    if _CACHE is not None:
        return _CACHE
    if GEN_FILE.exists():
        _CACHE = json.loads(GEN_FILE.read_text(encoding='utf-8'))
        return _CACHE
    # 文件不存在且无缓存：说明已被清理，回退到当前仓库状态
    # （此时报告已定稿，不应再落盘重建）
    _CACHE = _create_generation()
    return _CACHE


def input_head() -> str:
    """本轮输入 HEAD：取自生成记录，全轮恒定。"""
    return generation()['input_head']


def generated_at() -> str:
    """本轮统一生成时间：五份报告必须完全相同。"""
    return generation()['generated_at']


def generation_id() -> str:
    return generation()['generation_id']


def report_header() -> list:
    """五份报告共用的头部（三行完全一致）。"""
    g = generation()
    return [
        '**输入 HEAD**：`%s`' % g['input_head'],
        '**生成时间**：%s' % g['generated_at'],
        '**修订版本**：%s' % g['generation_id'],
        '**报告批次**：%s' % g['generation_id'],
        '**生成ID**：`%s`' % g['generation_id'],
    ]
