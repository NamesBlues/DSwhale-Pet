"""工作进度面板：右键桌宠 →「工作进度」打开，显示今天的任务进度金条。

任务靠点桌宠三下 +1，满 task_goal（默认 100）为止。
面板是个 Popup 小窗：点别处自动关闭，不挡事。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

GOLD = QColor(214, 165, 49)
GOLD_DARK = QColor(166, 122, 26)
TRACK = QColor(240, 231, 210)
TEXT_DARK = QColor(58, 52, 40)
TEXT_MUTED = QColor(128, 122, 106)
PANEL_BG = QColor(255, 253, 248, 246)


class WorkProgressPanel(QWidget):
    def __init__(self, cfg, worklog) -> None:
        super().__init__(None)
        self.cfg = cfg
        self.work = worklog

        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setFixedSize(262, 108)

        self._title_font = QFont("Microsoft YaHei UI")
        self._title_font.setPixelSize(13)
        self._title_font.setWeight(QFont.DemiBold)
        self._count_font = QFont("Microsoft YaHei UI")
        self._count_font.setPixelSize(16)
        self._count_font.setWeight(QFont.DemiBold)
        self._hint_font = QFont("Microsoft YaHei UI")
        self._hint_font.setPixelSize(10)

    # ---------- 对外接口 ----------

    def show_at(self, global_pos: QPoint) -> None:
        """在右键点附近弹出；贴屏幕边缘时自动往回挪。"""
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        x = global_pos.x() - self.width() + 20
        y = global_pos.y() - self.height() - 10
        if screen is not None:
            geo = screen.availableGeometry()
            x = min(max(x, geo.left() + 4), max(geo.left() + 4, geo.right() - self.width() - 4))
            y = min(max(y, geo.top() + 4), max(geo.top() + 4, geo.bottom() - self.height() - 4))
        self.move(x, y)
        self.update()
        self.show()
        self.raise_()

    def refresh(self) -> None:
        if self.isVisible():
            self.update()

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        body = QRectF(0.9, 0.9, self.width() - 1.8, self.height() - 1.8)
        path = QPainterPath()
        path.addRoundedRect(body, 12, 12)
        painter.fillPath(path, PANEL_BG)
        painter.setPen(QPen(GOLD, 2.0))
        painter.drawPath(path)

        pad = 14
        count = self.work.task_count()
        goal = self.work.task_goal()

        painter.setFont(self._title_font)
        painter.setPen(TEXT_DARK)
        painter.drawText(
            QRectF(pad, 10, self.width() - pad * 2, 20),
            Qt.AlignLeft | Qt.AlignVCenter,
            "今日工作进度",
        )

        painter.setFont(self._count_font)
        painter.setPen(GOLD_DARK)
        painter.drawText(
            QRectF(pad, 8, self.width() - pad * 2, 24),
            Qt.AlignRight | Qt.AlignVCenter,
            f"{count} / {goal}",
        )

        # 金色进度条
        bar_rect = QRectF(pad, 46, self.width() - pad * 2, 10)
        radius = bar_rect.height() / 2.0
        track = QPainterPath()
        track.addRoundedRect(bar_rect, radius, radius)
        painter.fillPath(track, TRACK)

        fill_w = bar_rect.width() * self.work.task_percent() / 100.0
        if fill_w > 0.2:
            fill_rect = QRectF(
                bar_rect.left(),
                bar_rect.top(),
                max(min(fill_w, bar_rect.width()), min(bar_rect.height(), bar_rect.width())),
                bar_rect.height(),
            )
            fill = QPainterPath()
            fill.addRoundedRect(fill_rect, radius, radius)
            painter.fillPath(fill, GOLD)

        painter.setFont(self._hint_font)
        painter.setPen(TEXT_MUTED)
        hint = f"点桌宠三下 +1，满 {goal} 即完成今日目标"
        painter.drawText(
            QRectF(pad, 66, self.width() - pad * 2, 18),
            Qt.AlignLeft | Qt.AlignVCenter,
            hint,
        )
