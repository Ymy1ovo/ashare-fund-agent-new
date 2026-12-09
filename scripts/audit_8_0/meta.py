"""本轮元数据的唯一来源，避免各脚本各写一套。"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GIT = r'D:\software\Git\Git\cmd\git.exe'

PHASE = '3B-8.0.1.1.2'

# 历史溯源（用于说明数据来源，**不是**本轮输入 HEAD）
SOURCE_PHASE_440 = '3B-6.2.3.4.4.0.1'
SOURCE_PHASE_420 = '3B-6.2.3.4.2.0'


def input_head() -> str:
    """本轮输入 HEAD = 当前仓库 HEAD（生成报告时的基线）。"""
    return subprocess.run([GIT, 'rev-parse', 'HEAD'], cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def report_header(title_phase: str = '3B-8.0') -> list:
    """统一报告头部。五份报告共用同一批次信息。"""
    from datetime import datetime
    return [
        '**输入 HEAD**：`%s`' % input_head(),
        '**生成时间**：%s' % datetime.now().isoformat(),
        '**修订版本**：%s' % PHASE,
        '**报告批次**：%s' % PHASE,
    ]
