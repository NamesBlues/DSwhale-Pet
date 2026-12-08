"""把各个部件组装起来，并管理说话节奏、托盘状态、单实例、工作计时。"""

from __future__ import annotations

import os
import random
from datetime import datetime
from typing import Optional

from PySide6.QtCore import QObject, QPoint, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from autostart import is_enabled, set_enabled
from bubble import BubbleWindow
from config import (
    ASSETS_DIR,
    Config,
    bubble_lines,
    end_work_line,
    pet_image_path,
    progress_lines,
    rest_line,
    startup_line,
    task_full_line,
    task_line,
)
from dayclock import TimeBarsHUD, day_percent
from panels import WorkProgressPanel
from pet import PetWindow
from phrases import format_line
from settings_dialog import SettingsDialog
from tray import PetTray
from worklog import WorkLog, in_work_window

SERVER_NAME = "OrcaDesktopPet-single-instance"

# 工作状态每隔这么久（秒）落一次盘，免得异常退出丢太多计时
SAVE_EVERY_TICKS = 60


def _acquire_single_instance() -> Optional[QLocalServer]:
    """返回 QLocalServer 表示本次是第一个实例；返回 None 表示已有实例在跑。"""
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return None

    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)
    return server


class PetApp(QObject):
    def __init__(self, qapp: QApplication) -> None:
        super().__init__()
        self.qapp = qapp
        self.cfg = Config.load()
        self._settings_dialog: Optional[SettingsDialog] = None
        self._close_menu: Optional[QMenu] = None
        self._switch_menu: Optional[QMenu] = None
        self._menu_pos: Optional[QPoint] = None
        self._save_ticks = 0

        self.work = WorkLog(self.cfg)
        self.pet = PetWindow(self.cfg)
        self.bubble = BubbleWindow(self.cfg)
        self.hud = TimeBarsHUD(self.cfg, self.work)
        self.progress_panel = WorkProgressPanel(self.cfg, self.work)
        self.tray = PetTray(
            visible=True,
            autostart=is_enabled(),
        )

        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._on_idle)

        # 1 秒一跳：推进工作计时、刷新两条进度条、检测 8 点 / 20 点 / 跨天
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._on_clock_tick)

        self._wire()

        # 配置里的开机自启是「期望值」，注册表是「实际值」，不一致就以配置为准同步一次
        if bool(self.cfg["autostart"]) != is_enabled():
            self._apply_autostart(bool(self.cfg["autostart"]))
        self.tray.set_autostart_checked(is_enabled())

    def _wire(self) -> None:
        self.tray.visibility_toggled.connect(self.set_pet_visible)
        self.tray.speak_requested.connect(lambda: self.speak(force=True))
        self.tray.sway_requested.connect(self.pet.sway)
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.autostart_toggled.connect(self._apply_autostart)
        self.tray.open_assets_requested.connect(self._open_assets)
        self.tray.quit_requested.connect(self.quit)
        self.tray.menu_opening.connect(self._refresh_tray_progress)
        self.pet.clicked.connect(self._on_pet_clicked)
        self.pet.double_clicked.connect(self.pet.sway)
        self.pet.triple_clicked.connect(self._on_triple_click)
        self.pet.position_changed.connect(self._follow_pet)
        self.pet.moved.connect(self._on_pet_moved)
        self.pet.context_requested.connect(self._show_close_menu)
        self.pet.hidden_by_user.connect(self._on_pet_hidden)

    # ---------- 启动 ----------

    def start(self) -> None:
        self.pet.restore_position()
        self.pet.show()
        self.pet.raise_()

        self._place_hud()
        self._refresh_tray_progress()
        self._schedule_next()
        self._clock_timer.start()
        QTimer.singleShot(700, self._greet_on_start)

    def _greet_on_start(self, now: Optional[datetime] = None) -> None:
        """8 点~20 点打开说「开始工作吧！」；20 点后打开说「辛苦了」；
        8 点前打开什么都不说，等 8 点整由时钟触发。"""
        if not self.cfg["startup_greeting"]:
            return
        now = now or datetime.now()
        start = int(self.cfg.get("work_start_hour", 8))
        end = int(self.cfg.get("work_end_hour", 20))
        if in_work_window(now, start, end):
            self.speak(text=startup_line(self.cfg), force=True)
        elif now.hour >= start and now.hour >= end:
            self.speak(text=end_work_line(self.cfg), force=True)

    # ---------- 每秒一跳 ----------

    def _on_clock_tick(self) -> None:
        events = self.work.tick()
        self.hud.refresh()

        if "work_start" in events:
            self.speak(text=startup_line(self.cfg))
        if "work_end" in events:
            self.speak(text=end_work_line(self.cfg))
        if "work_warning" in events:
            self.speak(text=rest_line(self.cfg))

        self._refresh_tray_progress()
        self.progress_panel.refresh()

        self._save_ticks += 1
        if self._save_ticks >= SAVE_EVERY_TICKS:
            self._save_ticks = 0
            self.work.save()

    # ---------- 说话 ----------

    def speak(self, text: Optional[str] = None, force: bool = False) -> None:
        if not force and not self.pet.isVisible():
            return
        if text is None:
            text = self._pick_line()
        if not text:
            return
        self.bubble.show_text(text, self.pet.frameGeometry())

    def _pick_line(self) -> str:
        """从台词库里挑一句，按配置决定要不要混进时间进度播报。"""
        pool = []
        for line in bubble_lines(self.cfg):
            # 启动问候那句不参与随机，免得每次启动/点击都说同一句
            if line == startup_line(self.cfg):
                continue
            pool.append(format_line(line))
        if bool(self.cfg.get("day_progress_bubbles")):
            pool.extend(format_line(line) for line in progress_lines(self.cfg))
        if not pool:
            pool = [format_line(line) for line in bubble_lines(self.cfg)]
        return random.choice(pool) if pool else ""

    def _schedule_next(self) -> None:
        low = float(self.cfg["bubble_interval_min"])
        high = float(self.cfg["bubble_interval_max"])
        if high < low:
            low, high = high, low
        self._idle_timer.start(max(3000, int(random.uniform(low, high) * 1000)))

    def _on_idle(self) -> None:
        self.speak()
        self._schedule_next()

    def _on_pet_clicked(self) -> None:
        if self.cfg["click_to_speak"]:
            self.speak(force=True)

    # ---------- 工作进度 ----------

    def _on_triple_click(self) -> None:
        """点桌宠三下：今日任务 +1。"""
        count, added = self.work.add_task()
        self.work.save()
        self.progress_panel.refresh()
        self._refresh_tray_progress()
        goal = self.work.task_goal()
        if added:
            self.speak(text=task_line(self.cfg).format(count=count, goal=goal), force=True)
        else:
            self.speak(text=task_full_line(self.cfg).format(goal=goal), force=True)

    def _show_progress_panel(self) -> None:
        """右键菜单里的「工作进度」：在点击位置旁边弹出金条面板。"""
        pos = self._menu_pos or self.pet.frameGeometry().center()
        # 等菜单关掉再弹，否则会被菜单的鼠标抓取立刻收走
        QTimer.singleShot(60, lambda: self.progress_panel.show_at(pos))

    # ---------- 时长进度条 ----------

    def _place_hud(self) -> None:
        if not self.hud.enabled() or not self.pet.isVisible():
            self.hud.hide()
            return
        self.hud.place_on(self.pet.frameGeometry())

    def _refresh_tray_progress(self) -> None:
        parts = []
        if bool(self.cfg.get("show_total_time", True)):
            parts.append(f"总时长 {day_percent()}%")
        if bool(self.cfg.get("show_work_time", True)):
            work_text = f"工作时长 {int(self.work.work_percent())}%"
            if self.work.over_warning():
                work_text += "（请休息）"
            parts.append(work_text)
        parts.append(f"任务 {self.work.task_count()}/{self.work.task_goal()}")
        self.tray.set_progress_text("  ·  ".join(parts))

    def _on_toggle_total(self, enabled: bool) -> None:
        self.work.set_show_total(enabled)
        self._after_switch()

    def _on_toggle_work(self, enabled: bool) -> None:
        self.work.set_show_work(enabled)
        self._after_switch()

    def _after_switch(self) -> None:
        self.work.save()
        self.hud.reload()
        self._place_hud()
        self._refresh_tray_progress()

    def _sync_menu_state(self) -> None:
        for action, key in (
            (self._total_action, "show_total_time"),
            (self._work_action, "show_work_time"),
        ):
            action.blockSignals(True)
            action.setChecked(bool(self.cfg.get(key, True)))
            action.blockSignals(False)

    # ---------- 窗口控制 ----------

    def set_pet_visible(self, visible: bool) -> None:
        self.tray.set_visible_checked(visible)
        if visible:
            self.pet.show()
            self.pet.raise_()
            self._place_hud()
        else:
            self.bubble.hide_now()
            self.progress_panel.hide()
            self.hud.hide()
            self.pet.hide()

    def show_from_other_instance(self) -> None:
        """第二个实例被启动时，把已经跑着的这个叫出来。"""
        self.set_pet_visible(True)

    def _on_pet_hidden(self) -> None:
        """Alt+F4 把桌宠藏起来时，气泡、进度条、面板也要一起消失。"""
        self.bubble.hide_now()
        self.progress_panel.hide()
        self.hud.hide()
        self.tray.set_visible_checked(False)

    def _on_pet_moved(self, position) -> None:
        self.cfg["pet_position"] = [position.x(), position.y()]
        self.cfg.save()

    def _follow_pet(self) -> None:
        """桌宠一移动，气泡和两条进度条就跟着走（拖拽过程中是连续调用的）。"""
        rect = self.pet.frameGeometry()
        self.bubble.follow(rect)
        if self.hud.isVisible():
            self.hud.follow(rect)

    # ---------- 右键菜单 ----------

    def _build_close_menu(self) -> QMenu:
        """桌宠右键菜单：开关（总时长 / 工作时长）、工作进度、关闭小鲸鱼。"""
        menu = QMenu()
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #f4f6fb;
                border: 2px solid #3b74d1;
                padding: 4px;
            }
            QMenu::item {
                color: #23508f;
                padding: 7px 22px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #3b74d1;
                color: #ffffff;
            }
            """
        )

        switches = menu.addMenu("开关")
        # 存一份引用：PySide 里 addMenu 返回的对象要有人持有，否则可能被回收
        self._switch_menu = switches
        self._total_action = switches.addAction("总时长")
        self._total_action.setCheckable(True)
        self._total_action.toggled.connect(self._on_toggle_total)
        self._work_action = switches.addAction("工作时长")
        self._work_action.setCheckable(True)
        self._work_action.toggled.connect(self._on_toggle_work)

        progress = menu.addAction("工作进度")
        progress.triggered.connect(self._show_progress_panel)

        menu.addSeparator()
        action = menu.addAction("关闭小鲸鱼")
        action.triggered.connect(self.quit)
        return menu

    def _show_close_menu(self, global_pos: QPoint) -> None:
        if self._close_menu is None:
            self._close_menu = self._build_close_menu()
        self._menu_pos = global_pos
        self._sync_menu_state()
        # popup() 而不是 exec()：不阻塞事件循环，点别处会自动收起
        self._close_menu.popup(global_pos)

    # ---------- 设置 ----------

    def open_settings(self) -> None:
        if self._settings_dialog is None:
            self._settings_dialog = SettingsDialog(self.cfg)
            self._settings_dialog.finished.connect(self._on_settings_closed)
        self._settings_dialog.show()
        self._settings_dialog.raise_()
        self._settings_dialog.activateWindow()

    def _on_settings_closed(self, result: int) -> None:
        dialog = self._settings_dialog
        self._settings_dialog = None
        if dialog is None:
            return
        dialog.deleteLater()
        if result != SettingsDialog.Accepted:
            return

        old_top = bool(self.cfg["always_on_top"])
        old_autostart = is_enabled()
        dialog.apply_to(self.cfg)

        if bool(self.cfg["always_on_top"]) != old_top:
            self.pet.apply_always_on_top()
        self.pet.reload()
        self.hud.reload()
        self._place_hud()
        self._refresh_tray_progress()

        if bool(self.cfg["autostart"]) != old_autostart:
            self._apply_autostart(bool(self.cfg["autostart"]))

        self.cfg.save()
        self._schedule_next()

    def _apply_autostart(self, enabled: bool) -> None:
        ok = set_enabled(enabled)
        actual = is_enabled()
        self.cfg["autostart"] = actual
        self.tray.set_autostart_checked(actual)
        if enabled and not ok:
            self.tray.show_message("虎鲸桌宠", "开机自启设置失败，请检查系统权限。")

    def _open_assets(self) -> None:
        target = ASSETS_DIR if ASSETS_DIR.exists() else ASSETS_DIR.parent
        try:
            os.startfile(str(target))  # noqa: S606 - Windows 桌面程序
        except OSError as exc:
            self.tray.show_message("虎鲸桌宠", f"打不开素材文件夹：{exc}")

    # ---------- 退出 ----------

    def quit(self) -> None:
        self.work.save()
        self.cfg.save()
        self._idle_timer.stop()
        self._clock_timer.stop()
        self.tray.hide()
        self.bubble.hide_now()
        self.progress_panel.hide()
        self.hud.hide()
        self.pet.quit_cleanly()
        self.qapp.quit()


def _check_assets() -> Optional[str]:
    image = pet_image_path(Config.load())
    if not image.exists():
        return (
            f"找不到桌宠素材：\n{image}\n\n"
            "请先在项目目录执行：\n    python tools/prepare_assets.py"
        )
    return None


def run() -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("OrcaDesktopPet")
    app.setQuitOnLastWindowClosed(False)

    problem = _check_assets()
    if problem:
        QMessageBox.critical(None, "虎鲸桌宠", problem)
        return 1

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, "虎鲸桌宠", "当前系统托盘不可用，可能无法正常操作桌宠。")

    server = _acquire_single_instance()
    if server is None:
        return 0

    pet_app = PetApp(app)
    if server is not None:
        server.newConnection.connect(pet_app.show_from_other_instance)

    pet_app.start()
    return app.exec()
