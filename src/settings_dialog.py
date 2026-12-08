"""设置对话框。"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config import CONFIG_PATH, DEFAULTS, DEFAULT_PET_IMAGE, pet_images


class SettingsDialog(QDialog):
    """改完点保存才写回配置。"""

    def __init__(self, cfg, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("虎鲸桌宠 · 设置")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumWidth(380)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)

        # 分组越来越多，小屏幕一屏放不下：内容进滚动区，保存按钮固定在最下面
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(content)

        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            self.setMaximumHeight(int(screen.availableGeometry().height() * 0.85))
            # 打开时给个舒服的高度；小屏幕上会被上面的上限压住，内容照样能滚动
            preferred_h = min(820, int(screen.availableGeometry().height() * 0.9))
        else:
            preferred_h = 820
        self.resize(420, preferred_h)

        # ---- 外观 ----
        appearance = QGroupBox("外观")
        form = QFormLayout(appearance)

        self.pet_image = QComboBox()
        for path in pet_images():
            self.pet_image.addItem(path.stem, path.name)
        current = str(cfg.get("pet_image") or DEFAULT_PET_IMAGE)
        index = self.pet_image.findData(current)
        if index >= 0:
            self.pet_image.setCurrentIndex(index)
        self.pet_image.setMaximumWidth(200)
        form.addRow("角色立绘", self.pet_image)

        self.scale_slider = QSlider(Qt.Horizontal)
        self.scale_slider.setRange(20, 250)
        self.scale_slider.setValue(round(float(cfg["pet_scale"]) * 100))
        self.scale_label = QLabel()
        self._sync_scale_label(self.scale_slider.value())
        self.scale_slider.valueChanged.connect(self._sync_scale_label)
        scale_row = QHBoxLayout()
        scale_row.addWidget(self.scale_slider, 1)
        scale_row.addWidget(self.scale_label)
        form.addRow("桌宠大小", self._wrap(scale_row))

        self.bubble_scale = QDoubleSpinBox()
        self.bubble_scale.setRange(0.2, 2.0)
        self.bubble_scale.setSingleStep(0.05)
        self.bubble_scale.setValue(float(cfg["bubble_scale"]))
        self.bubble_scale.setMaximumWidth(90)
        form.addRow("气泡大小", self.bubble_scale)

        self.always_on_top = QCheckBox("始终显示在其他窗口上方")
        self.always_on_top.setChecked(bool(cfg["always_on_top"]))
        form.addRow("", self.always_on_top)

        self.pixel_hit = QCheckBox("只在角色本体上响应鼠标（透明处点击穿透）")
        self.pixel_hit.setChecked(bool(cfg["pixel_perfect_hit"]))
        form.addRow("", self.pixel_hit)

        content_layout.addWidget(appearance)

        # ---- 摇摆 ----
        sway = QGroupBox("摇摆（双击桌宠，或托盘菜单「摇一摇」）")
        form_sway = QFormLayout(sway)

        self.sway_amplitude = QDoubleSpinBox()
        self.sway_amplitude.setRange(0.0, 30.0)
        self.sway_amplitude.setSingleStep(1.0)
        self.sway_amplitude.setSuffix(" °")
        self.sway_amplitude.setValue(float(cfg["sway_amplitude"]))
        self.sway_amplitude.setMaximumWidth(110)
        form_sway.addRow("倾斜幅度", self.sway_amplitude)

        self.sway_cycles = QDoubleSpinBox()
        self.sway_cycles.setRange(0.5, 10.0)
        self.sway_cycles.setSingleStep(0.5)
        self.sway_cycles.setSuffix(" 次")
        self.sway_cycles.setValue(float(cfg["sway_cycles"]))
        self.sway_cycles.setMaximumWidth(110)
        form_sway.addRow("来回次数", self.sway_cycles)

        self.sway_duration = QDoubleSpinBox()
        self.sway_duration.setRange(0.2, 5.0)
        self.sway_duration.setSingleStep(0.1)
        self.sway_duration.setSuffix(" 秒")
        self.sway_duration.setValue(float(cfg["sway_duration"]))
        self.sway_duration.setMaximumWidth(110)
        form_sway.addRow("持续时间", self.sway_duration)

        content_layout.addWidget(sway)

        # ---- 说话 ----
        talking = QGroupBox("说话")
        form2 = QFormLayout(talking)

        self.greeting = QCheckBox("启动时打招呼")
        self.greeting.setChecked(bool(cfg["startup_greeting"]))
        form2.addRow("", self.greeting)

        self.click_speak = QCheckBox("点击桌宠时说一句")
        self.click_speak.setChecked(bool(cfg["click_to_speak"]))
        form2.addRow("", self.click_speak)

        self.duration = QDoubleSpinBox()
        self.duration.setRange(1.0, 30.0)
        self.duration.setSingleStep(0.5)
        self.duration.setSuffix(" 秒")
        self.duration.setValue(float(cfg["bubble_duration"]))
        self.duration.setMaximumWidth(110)
        form2.addRow("气泡停留", self.duration)

        self.interval_min = QSpinBox()
        self.interval_min.setRange(3, 3600)
        self.interval_min.setSuffix(" 秒")
        self.interval_min.setValue(round(float(cfg["bubble_interval_min"])))
        self.interval_min.setMaximumWidth(90)
        self.interval_max = QSpinBox()
        self.interval_max.setRange(3, 3600)
        self.interval_max.setSuffix(" 秒")
        self.interval_max.setValue(round(float(cfg["bubble_interval_max"])))
        self.interval_max.setMaximumWidth(90)
        interval_row = QHBoxLayout()
        interval_row.addWidget(self.interval_min)
        interval_row.addWidget(QLabel("～"))
        interval_row.addWidget(self.interval_max)
        interval_row.addStretch(1)
        form2.addRow("随机说话间隔", self._wrap(interval_row))

        content_layout.addWidget(talking)

        # ---- 时长与进度 ----
        progress = QGroupBox("时长与进度（桌宠旁边的进度条）")
        form_progress = QFormLayout(progress)

        self.show_total_time = QCheckBox("显示总时长（蓝条：一天过去多少）")
        self.show_total_time.setChecked(bool(cfg["show_total_time"]))
        form_progress.addRow("", self.show_total_time)

        self.show_work_time = QCheckBox("显示工作时长（紫条：打开即开始计时）")
        self.show_work_time.setChecked(bool(cfg["show_work_time"]))
        form_progress.addRow("", self.show_work_time)

        self.work_start = QSpinBox()
        self.work_start.setRange(0, 23)
        self.work_start.setSuffix(" 点")
        self.work_start.setValue(int(cfg["work_start_hour"]))
        self.work_start.setMaximumWidth(90)
        self.work_end = QSpinBox()
        self.work_end.setRange(0, 23)
        self.work_end.setSuffix(" 点")
        self.work_end.setValue(int(cfg["work_end_hour"]))
        self.work_end.setMaximumWidth(90)
        work_row = QHBoxLayout()
        work_row.addWidget(self.work_start)
        work_row.addWidget(QLabel("～"))
        work_row.addWidget(self.work_end)
        work_row.addStretch(1)
        form_progress.addRow("工作时段", self._wrap(work_row))

        self.work_warning = QSpinBox()
        self.work_warning.setRange(30, 100)
        self.work_warning.setSuffix(" %")
        self.work_warning.setValue(round(float(cfg["work_warning_percent"])))
        self.work_warning.setMaximumWidth(100)
        form_progress.addRow("超时警告阈值", self.work_warning)

        self.task_goal = QSpinBox()
        self.task_goal.setRange(1, 999)
        self.task_goal.setSuffix(" 个")
        self.task_goal.setValue(int(cfg["task_goal"]))
        self.task_goal.setMaximumWidth(100)
        form_progress.addRow("每日任务目标", self.task_goal)

        self.hud_position = QComboBox()
        for label, value in (
            ("桌宠下方", "bottom"),
            ("桌宠左侧", "left"),
            ("桌宠右侧", "right"),
        ):
            self.hud_position.addItem(label, value)
        index = self.hud_position.findData(str(cfg["hud_position"]))
        if index >= 0:
            self.hud_position.setCurrentIndex(index)
        self.hud_position.setMaximumWidth(140)
        form_progress.addRow("进度条位置", self.hud_position)

        self.progress_bubbles = QCheckBox("偶尔用气泡播报今天过去多少")
        self.progress_bubbles.setChecked(bool(cfg["day_progress_bubbles"]))
        form_progress.addRow("", self.progress_bubbles)

        content_layout.addWidget(progress)

        # ---- 系统 ----
        system = QGroupBox("系统")
        form3 = QFormLayout(system)

        self.autostart = QCheckBox("开机自动启动")
        self.autostart.setChecked(bool(cfg["autostart"]))
        form3.addRow("", self.autostart)

        open_config = QPushButton("打开配置文件")
        open_config.clicked.connect(self._open_config)
        form3.addRow("", open_config)

        content_layout.addWidget(system)

        # ---- 按钮 ----
        root.addWidget(scroll, 1)
        buttons = QDialogButtonBox()
        reset = buttons.addButton("恢复默认", QDialogButtonBox.ResetRole)
        cancel = buttons.addButton("取消", QDialogButtonBox.RejectRole)
        save = buttons.addButton("保存", QDialogButtonBox.AcceptRole)
        save.setDefault(True)
        reset.clicked.connect(self._reset)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        root.addWidget(buttons)

    # ---------- 内部 ----------

    @staticmethod
    def _wrap(layout) -> "QWidget":  # noqa: F821 - 仅作类型提示
        from PySide6.QtWidgets import QWidget

        holder = QWidget()
        holder.setLayout(layout)
        return holder

    def _sync_scale_label(self, value: int) -> None:
        self.scale_label.setText(f"{value}%")
        self.scale_label.setMinimumWidth(44)
        self.scale_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def _open_config(self) -> None:
        if not CONFIG_PATH.exists():
            self.cfg.save()
        os.startfile(str(CONFIG_PATH))  # noqa: S606 - Windows 桌面程序，直接用系统默认程序打开

    def _reset(self) -> None:
        idx = self.pet_image.findData(str(DEFAULTS["pet_image"]))
        if idx >= 0:
            self.pet_image.setCurrentIndex(idx)
        self.scale_slider.setValue(round(float(DEFAULTS["pet_scale"]) * 100))
        self.bubble_scale.setValue(float(DEFAULTS["bubble_scale"]))
        self.always_on_top.setChecked(bool(DEFAULTS["always_on_top"]))
        self.pixel_hit.setChecked(bool(DEFAULTS["pixel_perfect_hit"]))
        self.sway_amplitude.setValue(float(DEFAULTS["sway_amplitude"]))
        self.sway_cycles.setValue(float(DEFAULTS["sway_cycles"]))
        self.sway_duration.setValue(float(DEFAULTS["sway_duration"]))
        self.greeting.setChecked(bool(DEFAULTS["startup_greeting"]))
        self.click_speak.setChecked(bool(DEFAULTS["click_to_speak"]))
        self.duration.setValue(float(DEFAULTS["bubble_duration"]))
        self.interval_min.setValue(round(float(DEFAULTS["bubble_interval_min"])))
        self.interval_max.setValue(round(float(DEFAULTS["bubble_interval_max"])))
        idx = self.hud_position.findData(str(DEFAULTS["hud_position"]))
        if idx >= 0:
            self.hud_position.setCurrentIndex(idx)
        self.show_total_time.setChecked(bool(DEFAULTS["show_total_time"]))
        self.show_work_time.setChecked(bool(DEFAULTS["show_work_time"]))
        self.work_start.setValue(int(DEFAULTS["work_start_hour"]))
        self.work_end.setValue(int(DEFAULTS["work_end_hour"]))
        self.work_warning.setValue(round(float(DEFAULTS["work_warning_percent"])))
        self.task_goal.setValue(int(DEFAULTS["task_goal"]))
        self.progress_bubbles.setChecked(bool(DEFAULTS["day_progress_bubbles"]))
        self.autostart.setChecked(bool(DEFAULTS["autostart"]))

    def apply_to(self, cfg) -> None:
        """把界面上的值写进配置对象（不落盘）。"""
        if self.pet_image.count():
            cfg["pet_image"] = self.pet_image.currentData()
        cfg["pet_scale"] = self.scale_slider.value() / 100.0
        cfg["bubble_scale"] = self.bubble_scale.value()
        cfg["always_on_top"] = self.always_on_top.isChecked()
        cfg["pixel_perfect_hit"] = self.pixel_hit.isChecked()
        cfg["sway_amplitude"] = self.sway_amplitude.value()
        cfg["sway_cycles"] = self.sway_cycles.value()
        cfg["sway_duration"] = self.sway_duration.value()
        cfg["startup_greeting"] = self.greeting.isChecked()
        cfg["click_to_speak"] = self.click_speak.isChecked()
        cfg["bubble_duration"] = self.duration.value()
        low = self.interval_min.value()
        high = self.interval_max.value()
        cfg["bubble_interval_min"] = float(min(low, high))
        cfg["bubble_interval_max"] = float(max(low, high))
        cfg["show_total_time"] = self.show_total_time.isChecked()
        cfg["show_work_time"] = self.show_work_time.isChecked()
        cfg["work_start_hour"] = self.work_start.value()
        cfg["work_end_hour"] = self.work_end.value()
        cfg["work_warning_percent"] = float(self.work_warning.value())
        cfg["task_goal"] = self.task_goal.value()
        cfg["hud_position"] = self.hud_position.currentData()
        cfg["day_progress_bubbles"] = self.progress_bubbles.isChecked()
        cfg["autostart"] = self.autostart.isChecked()
