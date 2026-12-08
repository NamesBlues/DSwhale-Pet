"""工作计时与任务计数。

口径（按产品需求定下的规则）：

- 工作时段默认 08:00 ~ 20:00，共 12 小时。
  工作时长百分比 = 今日**累计计时**的秒数 ÷ 12 小时，不是「工作时段里过了多久」。
  只有「工作时长」开关打开时才累计，关掉就停止计时。
- 20:00 之后不再累计（开关还开着也不计），次日 08:00 若开关仍开则自动继续。
- 每天 00:00 清零工作时长与任务数。
- 工作进度：点桌宠三下 +1，满 task_goal（默认 100）为止。
- 工作时长超过 warning_percent（默认 60%）发一次警告，之后条变红。
"""

from __future__ import annotations

from datetime import datetime, time as dtime
from typing import List, Optional, Tuple

DEFAULT_START_HOUR = 8
DEFAULT_END_HOUR = 20
DEFAULT_WARNING_PERCENT = 60.0
DEFAULT_TASK_GOAL = 100


def day_key(now: Optional[datetime] = None) -> str:
    """本地日期字符串，用来判断「是不是新的一天」。"""
    return (now or datetime.now()).strftime("%Y-%m-%d")


def work_span_seconds(cfg) -> float:
    """工作时段总长（秒）。支持跨夜配置（比如 20 点到次日 4 点）。"""
    start = int(cfg.get("work_start_hour", DEFAULT_START_HOUR)) % 24
    end = int(cfg.get("work_end_hour", DEFAULT_END_HOUR)) % 24
    hours = (end - start) % 24
    return (hours or 24) * 3600.0


def in_work_window(now: datetime, start_hour: int, end_hour: int) -> bool:
    """现在是否落在工作时段内（含左端、不含右端）。"""
    start = start_hour % 24
    end = end_hour % 24
    if start == end:
        return True
    hour = now.hour + now.minute / 60.0 + now.second / 3600.0
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def _crossed(prev: datetime, now: datetime, hour: int) -> bool:
    """从 prev 到 now 之间，是否跨过了某天的 hour:00 这个时刻。"""
    boundary = datetime.combine(now.date(), dtime(hour, 0))
    return prev < boundary <= now


class WorkLog:
    state_keys = (
        "work_day",
        "work_seconds",
        "work_warned",
        "task_day",
        "task_count",
    )

    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._last_now: Optional[datetime] = None
        # 启动时先把日期滚一遍：跨天打开就自动清零，不清的话昨天的时长会挂到今天
        self._ensure_day(datetime.now())

    # ---------- 读数 ----------

    def work_seconds(self) -> float:
        return float(self.cfg.get("work_seconds") or 0.0)

    def work_percent(self) -> float:
        span = work_span_seconds(self.cfg)
        return max(0.0, min(100.0, self.work_seconds() / span * 100.0))

    def warning_percent(self) -> float:
        value = float(self.cfg.get("work_warning_percent") or DEFAULT_WARNING_PERCENT)
        return max(1.0, min(100.0, value))

    def over_warning(self) -> bool:
        return self.work_percent() >= self.warning_percent()

    def task_count(self) -> int:
        return int(self.cfg.get("task_count") or 0)

    def task_goal(self) -> int:
        return max(1, int(self.cfg.get("task_goal") or DEFAULT_TASK_GOAL))

    def task_percent(self) -> float:
        return min(100.0, self.task_count() / self.task_goal() * 100.0)

    def show_work(self) -> bool:
        return bool(self.cfg.get("show_work_time", True))

    def in_window(self, now: Optional[datetime] = None) -> bool:
        now = now or datetime.now()
        return in_work_window(
            now,
            int(self.cfg.get("work_start_hour", DEFAULT_START_HOUR)),
            int(self.cfg.get("work_end_hour", DEFAULT_END_HOUR)),
        )

    # ---------- 计时 ----------

    def _ensure_day(self, now: datetime) -> bool:
        """跨天就把工作时长和任务清零。返回是否发生了跨天。"""
        today = day_key(now)
        changed = False

        if self.cfg.get("work_day") != today:
            self.cfg["work_day"] = today
            self.cfg["work_seconds"] = 0.0
            self.cfg["work_warned"] = False
            changed = True

        if self.cfg.get("task_day") != today:
            self.cfg["task_day"] = today
            self.cfg["task_count"] = 0
            changed = True
        return changed

    def tick(self, now: Optional[datetime] = None) -> List[str]:
        """推进一秒（由界面的 1 秒定时器调用）。返回该播报的事件列表。

        事件：work_start（到 8 点）、work_end（到 20 点）、work_warning（超阈值）、
        new_day（跨天清零）。
        """
        now = now or datetime.now()
        events: List[str] = []

        day_changed = self._ensure_day(now)
        if day_changed and self._last_now is not None:
            events.append("new_day")

        start_hour = int(self.cfg.get("work_start_hour", DEFAULT_START_HOUR))
        end_hour = int(self.cfg.get("work_end_hour", DEFAULT_END_HOUR))

        if self._last_now is not None:
            if _crossed(self._last_now, now, start_hour):
                events.append("work_start")
            if _crossed(self._last_now, now, end_hour):
                events.append("work_end")

        if self.show_work() and self.in_window(now):
            if self._last_now is None:
                increment = 0.0
            else:
                elapsed = (now - self._last_now).total_seconds()
                # 卡顿或睡眠回来时别一口气补上几个小时：最多补 3 秒
                increment = min(max(elapsed, 0.0), 3.0)
            span = work_span_seconds(self.cfg)
            self.cfg["work_seconds"] = min(span, self.work_seconds() + increment)

        if (
            self.show_work()
            and self.over_warning()
            and not bool(self.cfg.get("work_warned"))
        ):
            self.cfg["work_warned"] = True
            events.append("work_warning")

        self._last_now = now
        return events

    # ---------- 任务 ----------

    def add_task(self, now: Optional[datetime] = None) -> Tuple[int, bool]:
        """任务 +1。返回（当前任务数，是否真的加上了）。"""
        now = now or datetime.now()
        self._ensure_day(now)
        count = self.task_count()
        goal = self.task_goal()
        if count >= goal:
            return count, False
        count += 1
        self.cfg["task_count"] = count
        return count, True

    # ---------- 开关 ----------

    def set_show_total(self, enabled: bool) -> None:
        self.cfg["show_total_time"] = bool(enabled)

    def set_show_work(self, enabled: bool) -> None:
        self.cfg["show_work_time"] = bool(enabled)

    def save(self) -> None:
        self.cfg.save()
