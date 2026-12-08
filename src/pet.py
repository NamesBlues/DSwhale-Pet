"""桌宠主窗口：无边框、背景全透明、可拖拽、可点击、双击摇摆。"""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QTimer, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

from config import BASE_PET_HEIGHT, pet_image_path

# 超过这个像素距离才算「拖拽」，否则算「点击」
DRAG_THRESHOLD = 4
# 摇摆的阻尼衰减指数，越大停得越快
SWAY_DECAY = 1.6
# 两次点击间隔小于这个毫秒数，就算同一串连点
CLICK_CHAIN_GAP_MS = 400
# 第二下点完等这么久，看还有没有第三下：有就是三击（任务 +1），没有才算双击
TRIPLE_WINDOW_MS = 320


class PetWindow(QWidget):
    clicked = Signal()
    double_clicked = Signal()
    triple_clicked = Signal()
    moved = Signal(QPoint)
    position_changed = Signal()
    context_requested = Signal(QPoint)
    hidden_by_user = Signal()

    def __init__(self, cfg) -> None:
        super().__init__(None)
        self.cfg = cfg
        self._press_global: Optional[QPoint] = None
        self._press_window: Optional[QPoint] = None
        self._dragging = False
        self._allow_close = False
        self._source = QPixmap()
        self._pixmap = QPixmap()

        # 布局：立绘画在一个带内边距的窗口里，留出的边距供摇摆旋转使用
        self._image_w = 0
        self._image_h = 0
        self._pad_x = 0
        self._pad_y = 0

        # 摇摆动画：0 -> 1 的进度条，实际角度由阻尼正弦算出来
        self._angle = 0.0
        self._swaying = False
        self._sway_anim = QVariantAnimation(self)
        self._sway_anim.setStartValue(0.0)
        self._sway_anim.setEndValue(1.0)
        self._sway_anim.valueChanged.connect(self._on_sway_tick)
        self._sway_anim.finished.connect(self._on_sway_finished)

        # 单击/双击/三击判定：同一串连点按次数分流。
        # 单击要等一个双击窗口才兑现；双击还要再等一个三击窗口，确认没有第三下。
        self._click_count = 0
        self._last_release_at = 0.0
        self._single_timer = QTimer(self)
        self._single_timer.setSingleShot(True)
        self._single_timer.timeout.connect(self._flush_single_click)
        self._double_timer = QTimer(self)
        self._double_timer.setSingleShot(True)
        self._double_timer.timeout.connect(self._flush_double_click)

        self.setWindowTitle("虎鲸桌宠")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.OpenHandCursor)
        self._apply_flags()
        self.reload()

    # ---------- 窗口属性 ----------

    def _apply_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
        if self.cfg["always_on_top"]:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def apply_always_on_top(self) -> None:
        """改了「始终置顶」之后需要重建窗口标志并重新显示。"""
        was_visible = self.isVisible()
        position = self.pos()
        self._apply_flags()
        if was_visible:
            self.show()
            self.move(position)

    # ---------- 绘制 ----------

    def set_pet_image(self, filename: str) -> None:
        """换一张立绘（assets/ 下的文件名）。"""
        self.cfg["pet_image"] = filename
        self.reload()

    def reload(self) -> None:
        """按当前立绘和缩放重新载入、算好摇摆留白、重建点击区域。"""
        self._sway_anim.stop()
        self._angle = 0.0
        self._swaying = False

        self._source = QPixmap(str(pet_image_path(self.cfg)))

        scale = float(self.cfg["pet_scale"])
        if self._source.isNull():
            image_w, image_h = round(180 * scale), round(BASE_PET_HEIGHT * scale)
        else:
            # 以 BASE_PET_HEIGHT 为基准算高度，宽度按素材宽高比推出来，
            # 这样换任何比例的立绘都不会突然变得巨大或压扁。
            image_h = max(32, round(BASE_PET_HEIGHT * scale))
            image_w = max(24, round(image_h * self._source.width() / self._source.height()))
        self._image_w, self._image_h = image_w, image_h
        self._pad_x, self._pad_y = self._sway_padding(image_w, image_h)

        dpr = self._device_pixel_ratio()
        if not self._source.isNull():
            pixmap = self._source.scaled(
                max(1, round(image_w * dpr)),
                max(1, round(image_h * dpr)),
                Qt.IgnoreAspectRatio,
                Qt.SmoothTransformation,
            )
            pixmap.setDevicePixelRatio(dpr)
            self._pixmap = pixmap

        self.setFixedSize(image_w + 2 * self._pad_x, image_h + 2 * self._pad_y)
        self._apply_click_mask()
        self.update()

    def _sway_padding(self, image_w: int, image_h: int) -> tuple:
        """算出让图片绕底边中点摆到最大角度也不会被窗口裁掉的边距。

        绕底边中点旋转 theta 后，图片的水平半径会从 w/2 变成
        w/2*cos(theta) + h*sin(theta)，上下则各多探出 w/2*sin(theta)。
        """
        theta = math.radians(abs(float(self.cfg["sway_amplitude"])))
        half_w = image_w / 2.0
        pad_x = math.ceil(half_w * math.cos(theta) + image_h * math.sin(theta) - half_w) + 2
        pad_y = math.ceil(half_w * math.sin(theta)) + 2
        return max(0, pad_x), max(0, pad_y)

    def _device_pixel_ratio(self) -> float:
        screen = self.screen() or QGuiApplication.primaryScreen()
        return float(screen.devicePixelRatio()) if screen else 1.0

    def _apply_click_mask(self) -> None:
        """只让角色本体接收鼠标，全透明的地方点击可以穿透到桌面。

        mask 由 alpha > 0 的像素构成，也就是所有会被画出来的像素都保留在区域内，
        所以静止状态下渲染结果完全不变，纯粹是影响鼠标命中判定。
        """
        if not self.cfg["pixel_perfect_hit"] or self._source.isNull():
            self.clearMask()
            return
        image = (
            self._source.scaled(
                self._image_w, self._image_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )
            .toImage()
            .convertToFormat(QImage.Format_ARGB32)
        )
        region = self._alpha_region(image).translated(self._pad_x, self._pad_y)
        self.setMask(region)

    @staticmethod
    def _alpha_region(image: QImage) -> QRegion:
        """把 alpha > 0 的像素按行合并成横向矩形，拼成点击区域。"""
        region = QRegion()
        width, height = image.width(), image.height()
        for y in range(height):
            x = 0
            while x < width:
                if (image.pixel(x, y) >> 24) & 0xFF:
                    start = x
                    while x < width and (image.pixel(x, y) >> 24) & 0xFF:
                        x += 1
                    region = region.united(QRegion(start, y, x - start, 1))
                else:
                    x += 1
        return region

    @property
    def _pivot(self) -> QPointF:
        """旋转支点取图片底边中点 —— 像不倒翁一样原地左右摆。"""
        return QPointF(self._pad_x + self._image_w / 2.0, self._pad_y + self._image_h)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if abs(self._angle) > 0.01:
            pivot = self._pivot
            painter.translate(pivot)
            painter.rotate(self._angle)
            painter.translate(-pivot)
        painter.drawPixmap(QPointF(self._pad_x, self._pad_y), self._pixmap)

    # ---------- 摇摆 ----------

    def sway(self) -> None:
        """快速摇摆几下。重复触发会从头再来一次。"""
        if self._source.isNull():
            return
        self._sway_anim.stop()
        self._angle = 0.0
        self._swaying = True
        # 旋转后画出的像素会超出静止时的 mask，先撤掉，免得被裁掉一角；
        # 动画结束再装回去。代价只是这零点几秒内透明处也能点中。
        if self.cfg["pixel_perfect_hit"]:
            self.clearMask()
        self._sway_anim.setDuration(max(120, int(float(self.cfg["sway_duration"]) * 1000)))
        self._sway_anim.start()

    def stop_sway(self) -> None:
        self._sway_anim.stop()
        self._angle = 0.0
        self._swaying = False
        self.update()
        self._apply_click_mask()

    def is_swaying(self) -> bool:
        return self._swaying

    def image_size(self) -> tuple:
        """立绘本身的尺寸（不含摇摆留白）。"""
        return self._image_w, self._image_h

    def preview_sway(self, t: float) -> None:
        """把摇摆进度钉在 t（0~1）上，用来查看某个瞬间的姿态。"""
        self._on_sway_tick(t)

    def peak_progress(self) -> float:
        """第一个波峰出现在进度条上的位置。"""
        return 1.0 / (4.0 * max(0.5, float(self.cfg["sway_cycles"])))

    def sway_angle(self) -> float:
        """当前倾斜角度（度），自检和调试用。"""
        return self._angle

    def _on_sway_tick(self, value) -> None:
        t = max(0.0, min(1.0, float(value)))
        cycles = max(0.5, float(self.cfg["sway_cycles"]))
        amplitude = float(self.cfg["sway_amplitude"])
        # 阻尼正弦：sin 负责来回摆，衰减项保证 t=1 时正好回到 0。
        # 衰减会让第一个波峰够不到 amplitude，所以按第一个波峰的位置做归一化，
        # 好让「倾斜幅度」这个配置值就是实际能摆到的最大角度。
        first_peak = 1.0 / (4.0 * cycles)
        norm = (1.0 - first_peak) ** SWAY_DECAY
        wave = math.sin(2.0 * math.pi * cycles * t) * ((1.0 - t) ** SWAY_DECAY)
        self._angle = (amplitude * wave / norm) if norm > 1e-6 else 0.0
        self.update()

    def _on_sway_finished(self) -> None:
        self._angle = 0.0
        self._swaying = False
        self.update()
        self._apply_click_mask()

    # ---------- 位置 ----------

    def moveEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        """窗口每次移动都通知一次，气泡据此实时跟随。

        拖拽、恢复位置、改缩放都会走到这里；真正关键的是拖拽过程中的连续移动。
        """
        super().moveEvent(event)
        self.position_changed.emit()

    def restore_position(self) -> None:
        saved = self.cfg.get("pet_position")
        if (
            isinstance(saved, (list, tuple))
            and len(saved) == 2
            and all(isinstance(v, (int, float)) for v in saved)
        ):
            self.move(self._clamp_to_screen(QPoint(int(saved[0]), int(saved[1]))))
        else:
            self.move_to_default_corner()

    def move_to_default_corner(self) -> None:
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        margin = 40
        target = QPoint(
            geo.right() - self.width() - margin,
            geo.bottom() - self.height() - margin,
        )
        self.move(self._clamp_to_screen(target))

    def _clamp_to_screen(self, position: QPoint) -> QPoint:
        """保证窗口中心始终落在某个屏幕内，拖不出视野。"""
        center = position + QPoint(self.width() // 2, self.height() // 2)
        screen = (
            QGuiApplication.screenAt(center)
            or self.screen()
            or QGuiApplication.primaryScreen()
        )
        if screen is None:
            return position
        geo = screen.availableGeometry()
        x = min(max(center.x(), geo.left()), geo.right())
        y = min(max(center.y(), geo.top()), geo.bottom())
        return QPoint(x - self.width() // 2, y - self.height() // 2)

    # ---------- 鼠标交互 ----------

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.RightButton:
            # 右键：弹「关闭小鲸鱼」菜单（课上要藏的时候比翻托盘快）
            self.context_requested.emit(event.globalPosition().toPoint())
            event.accept()
            return
        if event.button() != Qt.LeftButton:
            return
        self._begin_press(event)
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """第二次按下时 Qt 发的是双击事件而不是 press。

        这里照样开始记录拖拽，单击/双击的判定统一放到松开时做，
        这样双击的第二次松开才能被吃掉，不会额外冒一个气泡。
        """
        if event.button() != Qt.LeftButton:
            return
        self._begin_press(event)
        event.accept()

    def _begin_press(self, event) -> None:
        self._press_global = event.globalPosition().toPoint()
        self._press_window = self.pos()
        self._dragging = False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press_global is None or not (event.buttons() & Qt.LeftButton):
            return
        delta = event.globalPosition().toPoint() - self._press_global
        if not self._dragging and delta.manhattanLength() > DRAG_THRESHOLD:
            self._dragging = True
            self.setCursor(Qt.ClosedHandCursor)
        if self._dragging:
            self.move(self._clamp_to_screen(self._press_window + delta))
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        was_dragging = self._dragging
        self._press_global = None
        self._press_window = None
        self._dragging = False
        self.setCursor(Qt.OpenHandCursor)

        if was_dragging:
            # 拖动就不算点击，顺手取消还没兑现的那次单击
            self._cancel_pending_click()
            self.moved.emit(self.pos())
        else:
            self._register_click()
        event.accept()

    def _register_click(self) -> None:
        """按连点次数分流：1=单击（等一等），2=双击（再等一等），3=三击（任务 +1）。"""
        now = time.monotonic()
        if now - self._last_release_at <= CLICK_CHAIN_GAP_MS / 1000.0:
            self._click_count += 1
        else:
            self._click_count = 1
        self._last_release_at = now

        if self._click_count == 1:
            self._single_timer.start(self._double_click_window_ms())
        elif self._click_count == 2:
            # 可能到此为止是双击，也可能还有第三下：先别摇摆
            self._single_timer.stop()
            self._double_timer.start(TRIPLE_WINDOW_MS)
        else:
            self._single_timer.stop()
            self._double_timer.stop()
            self._click_count = 0
            self.triple_clicked.emit()

    def _flush_single_click(self) -> None:
        if self._click_count == 1:
            self._click_count = 0
            self.clicked.emit()

    def _flush_double_click(self) -> None:
        if self._click_count == 2:
            self._click_count = 0
            self.double_clicked.emit()

    def _double_click_window_ms(self) -> int:
        window = int(self.cfg.get("double_click_window_ms") or 300)
        return max(120, min(1000, window))

    def _cancel_pending_click(self) -> None:
        self._click_count = 0
        self._single_timer.stop()
        self._double_timer.stop()

    # ---------- 生命周期 ----------

    def closeEvent(self, event) -> None:  # noqa: N802
        """点 X 或者 Alt+F4 只隐藏，真正退出走托盘菜单。"""
        if self._allow_close:
            event.accept()
        else:
            event.ignore()
            self.stop_sway()
            self.hide()
            # 藏起来之后气泡和进度胶囊也得跟着消失，不能留在桌面上
            self.hidden_by_user.emit()

    def quit_cleanly(self) -> None:
        self._cancel_pending_click()
        self._sway_anim.stop()
        self._allow_close = True
        self.close()
