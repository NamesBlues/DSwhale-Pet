"""时间进度：一天过去多少 + 今天工作了多久，画成桌宠旁边的两条小进度条。

- 总时长（蓝框）：00:00 ~ 24:00 已经过去多少。
- 工作时长（紫框）：今日累计计时 ÷ 工作时段总长（默认 08:00~20:00，共 12 小时）。
  超过阈值（默认 60%）整条变红，并在下面显示「！请休息！」。

工作进度的金条不在这里，走右键菜单的「工作进度」面板（panels.py）。
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Tuple

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from config import HUD_POSITIONS

DAY_SECONDS = 86400.0

# 三条的颜色约定：总时长蓝、工作时长紫、工作进度金（金条在 panels.py）
TOTAL_COLOR = QColor(59, 116, 209)
WORK_COLOR = QColor(122, 95, 208)
WARN_COLOR = QColor(214, 69, 69)

ROW_BG = QColor(255, 255, 255, 240)
LABEL_COLOR = QColor(74, 90, 114)
TRACK_COLOR = QColor(227, 232, 242)
WARN_TEXT = "！请休息！"


def day_progress(now: Optional[datetime] = None) -> float:
    """一天过去的比例，0.0 ~ 1.0。"""
    now = now or datetime.now()
    seconds = (
        now.hour * 3600
        + now.minute * 60
        + now.second
        + now.microsecond / 1_000_000.0
    )
    return max(0.0, min(1.0, seconds / DAY_SECONDS))


def day_percent(now: Optional[datetime] = None) -> int:
    """一天过去的整数百分比。夜里 23:59 是 99，不会提前跳到 100。"""
    return int(day_progress(now) * 100)


def hud_position(value) -> str:
    """把配置里的位置归一化成 bottom / left / right。"""
    text = str(value or "").strip().lower()
    return text if text in HUD_POSITIONS else "bottom"


class TimeBarsHUD(QWidget):
    """桌宠旁边的两条进度条：总时长 + 工作时长。"""

    def __init__(self, cfg, worklog) -> None:
        super().__init__(None)
        self.cfg = cfg
        self.work = worklog
        self._anchor: Optional[QRect] = None
        self._warn_shown = False

        # 尺寸与字体在 _build_metrics() 里按配置算好
        self._label_font = QFont("Microsoft YaHei UI")
        self._num_font = QFont("Microsoft YaHei UI")
        self._warn_font = QFont("Microsoft YaHei UI")
        self._pad = 7
        self._label_w = 40
        self._num_w = 30
        self._bar_w = 50
        self._bar_h = 5
        self._row_h = 22
        self._row_gap = 3
        self._warn_h = 15
        self._gap_label = 4
        self._gap_num = 4
        self._rows: List[str] = []

        self.setWindowTitle("虎鲸桌宠时间进度")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )

        self.reload()

    # ---------- 对外接口 ----------

    def reload(self) -> None:
        """配置或开关变了：重算尺寸、窗口标志、要不要显示。"""
        self._apply_window_flags()
        self._rebuild()

    def enabled(self) -> bool:
        return bool(self.cfg.get("show_total_time", True)) or bool(
            self.cfg.get("show_work_time", True)
        )

    def refresh(self) -> None:
        """每秒由 app 调一次：百分比变了才重画。"""
        warn = self._should_warn()
        if warn != self._warn_shown:
            self._warn_shown = warn
            self._rebuild()
            if self._anchor is not None and self.isVisible():
                self._place(self._anchor)
        self.update()

    def follow(self, anchor: QRect) -> None:
        """跟着桌宠的新位置重新定位。拖动时会被连续调用。"""
        self._anchor = anchor
        if self.isVisible():
            self._place(anchor)

    def place_on(self, anchor: QRect) -> None:
        """先记下锚点，再显示。两条都关掉就一直藏着。"""
        self._anchor = anchor
        if not self.enabled():
            self.hide()
            return
        self.refresh()
        self._rebuild()
        self._place(anchor)
        self.show()
        self.raise_()

    def percent_of(self, key: str) -> int:
        if key == "total":
            return day_percent()
        return int(self.work.work_percent())

    # ---------- 内部 ----------

    def _should_warn(self) -> bool:
        return bool(self.cfg.get("show_work_time", True)) and self.work.over_warning()

    def _apply_window_flags(self) -> None:
        """跟着桌宠的置顶设置走；改窗口标志会隐藏窗口，所以要按需重新 show。"""
        was_visible = self.isVisible()
        flags = (
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )
        if bool(self.cfg.get("always_on_top")):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def _rebuild(self) -> None:
        self._rows = []
        if bool(self.cfg.get("show_total_time", True)):
            self._rows.append("total")
        if bool(self.cfg.get("show_work_time", True)):
            self._rows.append("work")
        self._warn_shown = self._should_warn()
        self._build_metrics()

    def _build_metrics(self) -> None:
        scale = max(0.6, min(3.0, float(self.cfg.get("hud_scale") or 1.0)))
        self._label_font = QFont("Microsoft YaHei UI")
        self._label_font.setPixelSize(max(9, round(10 * scale)))
        self._num_font = QFont("Microsoft YaHei UI")
        self._num_font.setPixelSize(max(10, round(11 * scale)))
        self._num_font.setWeight(QFont.DemiBold)
        self._warn_font = QFont("Microsoft YaHei UI")
        self._warn_font.setPixelSize(max(9, round(10.5 * scale)))
        self._warn_font.setWeight(QFont.DemiBold)

        label_metrics = QFontMetrics(self._label_font)
        num_metrics = QFontMetrics(self._num_font)

        self._pad = max(5, round(7 * scale))
        self._gap_label = max(3, round(4 * scale))
        self._gap_num = max(3, round(4 * scale))
        self._bar_w = max(30, round(50 * scale))
        self._bar_h = max(3, round(5 * scale))
        self._row_gap = max(2, round(3 * scale))
        self._label_w = max(
            label_metrics.horizontalAdvance("总时长"),
            label_metrics.horizontalAdvance("工作时长"),
        )
        self._num_w = num_metrics.horizontalAdvance("100%")
        self._row_h = max(
            round(20 * scale), label_metrics.height() + 6, num_metrics.height() + 6
        )
        self._warn_h = QFontMetrics(self._warn_font).height() + 6

        width = (
            self._pad * 2
            + self._label_w
            + self._gap_label
            + self._bar_w
            + self._gap_num
            + self._num_w
        )
        height = len(self._rows) * self._row_h + max(0, len(self._rows) - 1) * self._row_gap
        if self._warn_shown:
            height += self._warn_h

        self.setFixedSize(max(70, round(width)), max(18, round(height)))
        self.update()

    def _place(self, anchor: QRect) -> None:
        width, height = self.width(), self.height()
        mode = hud_position(self.cfg.get("hud_position"))
        overlap_x = max(2, round(width * 0.06))
        side_y = anchor.bottom() - height - round(anchor.height() * 0.05)

        if mode == "left":
            x = anchor.left() - width + overlap_x
            y = side_y
        elif mode == "right":
            x = anchor.right() - overlap_x
            y = side_y
        else:
            x = anchor.center().x() - width // 2
            y = anchor.bottom() + 2

        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            # 下面塞不下（桌宠贴着底边）就自动挪到侧面，别盖住桌宠
            if mode == "bottom" and y + height > geo.bottom() - 4:
                if anchor.right() + width + 6 <= geo.right():
                    x, y = anchor.right() + 6, side_y
                elif anchor.left() - width - 6 >= geo.left():
                    x, y = anchor.left() - width - 6, side_y
            x = min(max(x, geo.left() + 4), max(geo.left() + 4, geo.right() - width - 4))
            y = min(max(y, geo.top() + 4), max(geo.top() + 4, geo.bottom() - height - 4))

        if self.pos().x() != x or self.pos().y() != y:
            self.move(x, y)

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        y = 0.0
        for index, key in enumerate(self._rows):
            if key == "total":
                label, percent, color = "总时长", self.percent_of("total"), TOTAL_COLOR
            else:
                label = "工作时长"
                percent = self.percent_of("work")
                color = WARN_COLOR if self._warn_shown else WORK_COLOR
            self._paint_row(painter, y, label, percent, color)
            y += self._row_h
            if index < len(self._rows) - 1:
                y += self._row_gap

        if self._warn_shown and self._rows:
            # 最后一行下面留 2px 再写警告，别贴着边框
            painter.setFont(self._warn_font)
            painter.setPen(WARN_COLOR)
            painter.drawText(
                QRectF(0, y + 2, self.width(), self._warn_h - 2),
                Qt.AlignHCenter | Qt.AlignVCenter,
                WARN_TEXT,
            )

    def _paint_row(
        self, painter: QPainter, y: float, label: str, percent: int, color: QColor
    ) -> None:
        width = float(self.width())
        row_h = float(self._row_h)

        body = QRectF(0.7, y + 0.7, width - 1.4, row_h - 1.4)
        radius = body.height() / 2.0
        path = QPainterPath()
        path.addRoundedRect(body, radius, radius)
        painter.fillPath(path, ROW_BG)
        border = QColor(color)
        border.setAlpha(190)
        painter.setPen(QPen(border, 1.3))
        painter.drawPath(path)

        # 标签
        painter.setFont(self._label_font)
        painter.setPen(LABEL_COLOR)
        label_rect = QRectF(self._pad, y, self._label_w, row_h)
        painter.drawText(label_rect, Qt.AlignLeft | Qt.AlignVCenter, label)

        # 进度条
        bar_x = self._pad + self._label_w + self._gap_label
        bar_rect = QRectF(bar_x, y + (row_h - self._bar_h) / 2.0, self._bar_w, self._bar_h)
        bar_radius = self._bar_h / 2.0
        track = QPainterPath()
        track.addRoundedRect(bar_rect, bar_radius, bar_radius)
        painter.fillPath(track, TRACK_COLOR)

        fill_w = bar_rect.width() * max(0, min(100, percent)) / 100.0
        if fill_w > 0.2:
            fill_rect = QRectF(
                bar_rect.left(),
                bar_rect.top(),
                max(min(fill_w, bar_rect.width()), min(self._bar_h, bar_rect.width())),
                bar_rect.height(),
            )
            fill = QPainterPath()
            fill.addRoundedRect(fill_rect, bar_radius, bar_radius)
            painter.fillPath(fill, color)

        # 百分比
        painter.setFont(self._num_font)
        painter.setPen(color)
        num_x = bar_rect.right() + self._gap_num
        num_rect = QRectF(num_x, y, self.width() - num_x - self._pad, row_h)
        painter.drawText(
            num_rect, Qt.AlignRight | Qt.AlignVCenter, f"{percent}%"
        )
