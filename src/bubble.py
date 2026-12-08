"""气泡窗口：全部由程序绘制的对话气泡，浮在桌宠头顶，永不接收鼠标事件。

不再读取任何气泡图片：圆角、尾巴、文字都是 QPainter 现画的，
所以改台词只改文字，缩放也不会糊（文字是矢量，按屏幕 DPR 重绘）。
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRect,
    QRectF,
    QTimer,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from config import BASE_BUBBLE_WIDTH

FADE_MS = 160
# 兜底：万一系统的窗口透明度动画没生效，600ms 后强制显示出来
SAFETY_MS = 600

# 气泡配色：和托盘、右键菜单同一套蓝白
BG_COLOR = QColor("#f8faff")
BORDER_COLOR = QColor("#3b74d1")
TEXT_COLOR = QColor("#1f4e8c")

BASE_FONT_PX = 15
MIN_FONT_PX = 11


class BubbleWindow(QWidget):
    def __init__(self, cfg) -> None:
        super().__init__(None)
        self.cfg = cfg
        self._text = ""
        self._font = QFont("Microsoft YaHei UI")
        self._font.setPixelSize(BASE_FONT_PX)
        self._tail_x = 0.0
        self._tail_down = True  # True：气泡在上方，尾巴朝下

        # 排版尺寸，_measure() 里按配置算
        self._pad = 13
        self._radius = 14
        self._tail_h = 10
        self._tail_w = 18

        self.setWindowTitle("虎鲸桌宠气泡")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)

        self._safety_timer = QTimer(self)
        self._safety_timer.setSingleShot(True)
        self._safety_timer.timeout.connect(self._ensure_visible)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.InOutQuad)
        self._fade.finished.connect(self._on_fade_finished)

    # ---------- 对外接口 ----------

    def show_text(self, text: str, anchor: QRect) -> None:
        """在 anchor（桌宠的全局矩形）旁边说一句话。"""
        text = (text or "").strip()
        if not text:
            return
        self._text = text

        width, height = self._measure(text)
        self.setFixedSize(width, height)
        self._place(anchor)
        self.update()

        self._hide_timer.stop()
        self._safety_timer.stop()
        self._fade.stop()
        self.setWindowOpacity(0.0)
        self.show()

        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        self._safety_timer.start(SAFETY_MS)
        self._hide_timer.start(max(500, int(float(self.cfg["bubble_duration"]) * 1000)))

    def follow(self, anchor: QRect) -> None:
        """跟着桌宠的新位置重新定位。

        拖动桌宠时会连续调用，所以这里只挪窗口，绝不重置显示时长、
        也不碰淡入淡出和透明度 —— 否则气泡会一直在原地闪。
        """
        if not self.isVisible():
            return
        self._place(anchor)
        self.update()

    def fade_out(self) -> None:
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def hide_now(self) -> None:
        self._hide_timer.stop()
        self._safety_timer.stop()
        self._fade.stop()
        self.hide()

    # 供自检/调试用
    def text(self) -> str:
        return self._text

    def tail_down(self) -> bool:
        return self._tail_down

    # ---------- 排版 ----------

    def _measure(self, text: str) -> tuple:
        """算气泡该多大：文字自动换行，最大到 bubble_scale 对应的基准宽度。"""
        scale = max(0.2, min(3.0, float(self.cfg["bubble_scale"])))
        font_px = max(MIN_FONT_PX, round(BASE_FONT_PX * scale))
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(font_px)
        font.setWeight(QFont.Normal)

        pad = max(8, round(13 * scale))
        radius = max(7, round(14 * scale))
        tail_h = max(6, round(10 * scale))
        tail_w = max(10, round(18 * scale))
        max_text_w = max(110, round(BASE_BUBBLE_WIDTH * scale))

        metrics = QFontMetrics(font)
        bounds = metrics.boundingRect(
            QRect(0, 0, max_text_w, 100000),
            int(Qt.TextWordWrap | Qt.AlignLeft),
            text,
        )
        # boundingRect 在个别字体会少算一两个像素，留点余量免得最后一笔被裁
        text_w = min(max_text_w, max(1, bounds.width() + 2))
        text_h = max(metrics.height(), bounds.height() + 2)

        self._font = font
        self._pad = pad
        self._radius = radius
        self._tail_h = tail_h
        self._tail_w = tail_w
        self._text_w = text_w
        self._text_h = text_h

        width = text_w + pad * 2
        height = text_h + pad * 2 + tail_h
        return width, height

    def _place(self, anchor: QRect) -> None:
        """气泡放在桌宠头顶，尾巴稍微压住脑袋；上方放不下就改到下方。"""
        width, height = self.width(), self.height()
        overlap = max(0, int(anchor.height() * float(self.cfg["bubble_gap"])))
        x = anchor.center().x() - width // 2
        y = anchor.top() - height + overlap
        tail_down = True

        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = min(max(x, geo.left() + 4), max(geo.left() + 4, geo.right() - width - 4))
            if y < geo.top() + 4:
                # 头顶空间不够：挪到脚下方，尾巴朝上
                tail_down = False
                y = min(anchor.bottom() - overlap, geo.bottom() - height - 4)

        self._tail_down = tail_down
        if self.pos().x() != x or self.pos().y() != y:
            self.move(x, y)

        # 尾巴始终指向桌宠：气泡被屏幕边缘挤偏时，尾巴跟着偏，不会指歪
        half = self._tail_w / 2.0 + self._radius
        tail_x = anchor.center().x() - x
        self._tail_x = min(max(float(tail_x), half), max(half, width - half))

    # ---------- 绘制 ----------

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        body, text_rect = self._body_rects()

        path = QPainterPath()
        path.addRoundedRect(body, self._radius, self._radius)
        tail = QPainterPath()
        half = self._tail_w / 2.0
        if self._tail_down:
            base_y = body.bottom() - 1.0
            tip_y = self.height() - 0.8
            tail.moveTo(self._tail_x - half, base_y)
            tail.lineTo(self._tail_x + half, base_y)
            tail.lineTo(self._tail_x, tip_y)
        else:
            base_y = body.top() + 1.0
            tip_y = 0.8
            tail.moveTo(self._tail_x - half, base_y)
            tail.lineTo(self._tail_x + half, base_y)
            tail.lineTo(self._tail_x, tip_y)
        tail.closeSubpath()
        path = path.united(tail)

        painter.fillPath(path, BG_COLOR)
        painter.setPen(QPen(BORDER_COLOR, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(path)

        painter.setFont(self._font)
        painter.setPen(TEXT_COLOR)
        painter.drawText(
            text_rect,
            int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignVCenter),
            self._text,
        )

    def _body_rects(self) -> tuple:
        """返回（气泡主体矩形，文字排版矩形）。"""
        width = float(self.width())
        height = float(self.height())
        tail_h = float(self._tail_h)
        if self._tail_down:
            body = QRectF(0.7, 0.7, width - 1.4, height - tail_h - 0.7)
        else:
            body = QRectF(0.7, tail_h + 0.7, width - 1.4, height - tail_h - 1.4)
        text_rect = body.adjusted(
            self._pad, self._pad, -self._pad, -self._pad
        )
        return body, text_rect

    # ---------- 淡入淡出 ----------

    def _ensure_visible(self) -> None:
        if self.isVisible() and self.windowOpacity() < 0.5:
            self.setWindowOpacity(1.0)

    def _on_fade_finished(self) -> None:
        if self.windowOpacity() < 0.02:
            self.hide()
