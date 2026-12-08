"""台词库：气泡里的文字全部由程序绘制，台词就放在这里 / config.json 里。

气泡不再读图片，所以「加一句新台词」只要往 `bubble_lines` 里加一行字符串。
台词里可以用这几个占位符，说话时会被替换成当前的时间进度：

    {percent}  一天过去的整数百分比，例如 62
    {left}     还剩百分之多少，例如 38
    {mood}     按进度自动挑的一句话，例如「下午刚过半」

    "今天已经过去 {percent}% 了"

占位符写错（比如 {precent}）不会崩，原样显示，方便一眼看出配错了。
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

# 启动时说的那句（默认值；config.json 里的 startup_line 优先）
DEFAULT_STARTUP_LINE = "开始工作吧！"

# 随机说话时会轮到的台词。想加就加，想删就删。
DEFAULT_LINES: List[str] = [
    "我喜欢你",
    "服务器繁忙，请稍后再试",
    "摸鱼一时爽，一直摸鱼一直爽",
    "记得喝水呀",
    "眼睛累了就看看远处",
    "今天也要好好吃饭",
    "别熬夜，会变丑",
    "我在呢，叫我一声就行",
]

# 带时间进度的台词。day_progress_bubbles 打开时会混进随机轮播里，
# 让桌宠偶尔主动播报一天过去了多少。
DEFAULT_PROGRESS_LINES: List[str] = [
    "今天已经过去 {percent}% 了",
    "{mood}，还剩 {left}%",
    "一天过了 {percent}%，你在干嘛呢",
]

# 按进度给一句氛围话，{mood} 用它
_MOODS = (
    (6, "天还没亮"),
    (12, "早上还在"),
    (18, "中午刚过"),
    (50, "下午刚开始"),
    (75, "下午刚过半"),
    (90, "快到傍晚了"),
    (100, "今天快收工了"),
)


def mood_for(percent: int) -> str:
    """按一天过去的百分比挑一句氛围话。"""
    for edge, text in _MOODS:
        if percent < edge:
            return text
    return _MOODS[-1][1]


def current_percent(now: Optional[datetime] = None) -> int:
    """当前一天过去了百分之多少（0~99）。"""
    now = now or datetime.now()
    seconds = (
        now.hour * 3600
        + now.minute * 60
        + now.second
        + now.microsecond / 1_000_000.0
    )
    return int(max(0.0, min(1.0, seconds / 86400.0)) * 100)


def format_line(line: str, percent: Optional[int] = None) -> str:
    """把台词里的 {percent} / {left} / {mood} 换成当前值。"""
    if percent is None:
        percent = current_percent()
    try:
        return line.format(
            percent=percent,
            left=max(0, 100 - percent),
            mood=mood_for(percent),
        )
    except (KeyError, IndexError, ValueError):
        # 占位符写错不该让桌宠哑掉，原样显示更能看出问题在哪
        return line
