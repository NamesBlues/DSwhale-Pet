"""把桌宠、气泡、两条进度条、工作进度面板合成到预览图上，方便直观检查绘制效果。

不会截用户桌面：只 grab 程序自己的窗口，贴到一张渐变底的画布上。

    .venv\\Scripts\\python.exe tools\\preview_ui.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from bubble import BubbleWindow  # noqa: E402
from config import Config  # noqa: E402
from dayclock import TimeBarsHUD  # noqa: E402
from panels import WorkProgressPanel  # noqa: E402
from pet import PetWindow  # noqa: E402
from worklog import WorkLog  # noqa: E402

DPR = 2


def canvas(width: int, height: int) -> tuple:
    pixmap = QPixmap(width * DPR, height * DPR)
    pixmap.setDevicePixelRatio(DPR)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    gradient = QLinearGradient(0, 0, 0, height)
    gradient.setColorAt(0.0, QColor("#e8f0fb"))
    gradient.setColorAt(1.0, QColor("#c9d9ef"))
    painter.fillRect(QRect(0, 0, width, height), gradient)
    return pixmap, painter


def paste(painter, widget, pos: QPoint) -> None:
    painter.drawPixmap(QPointF(pos.x(), pos.y()), widget.grab())


def worklog_for(cfg, work_percent=0.0, tasks=0) -> WorkLog:
    work = WorkLog(cfg)
    work.cfg["work_seconds"] = 12 * 3600 * work_percent / 100.0
    work.cfg["task_count"] = tasks
    return work


def preview_scene(app, cfg, out: Path) -> None:
    """桌宠 + 气泡 + 两条进度条。"""
    pet = PetWindow(cfg)
    pet.move(420, 380)
    pet.show()
    app.processEvents()

    bubble = BubbleWindow(cfg)
    bubble.show_text("开始工作吧！", pet.frameGeometry())
    QTest.qWait(300)
    bubble.setWindowOpacity(1.0)

    hud_cfg = Config(dict(cfg.data))
    hud_work = WorkLog(hud_cfg)
    hud_work.cfg["work_seconds"] = 12 * 3600 * 0.35
    hud = TimeBarsHUD(hud_cfg, hud_work)
    hud.place_on(pet.frameGeometry())
    app.processEvents()

    pixmap, painter = canvas(1100, 820)
    paste(painter, pet, pet.pos())
    painter.drawPixmap(QPointF(bubble.pos().x(), bubble.pos().y()), bubble.grab())
    paste(painter, hud, hud.pos())

    # 右边再放一份警告态（工作时长 61%）
    warn_cfg = Config(dict(cfg.data))
    warn_work = WorkLog(warn_cfg)
    warn_work.cfg["work_seconds"] = 12 * 3600 * 0.61
    warn_hud = TimeBarsHUD(warn_cfg, warn_work)
    warn_hud.place_on(QRect(760, 380, pet.width(), pet.height()))
    app.processEvents()
    paste(painter, warn_hud, warn_hud.pos())

    painter.end()
    pixmap.save(str(out))
    print(f"已生成 {out}（{pixmap.width()}x{pixmap.height()} 物理像素）")
    for widget in (pet, bubble, hud, warn_hud):
        widget.hide()


def preview_hud_states(app, cfg, out: Path) -> None:
    """三种状态横排：只显示总时长 / 两条都有 / 超过 60% 警告。"""
    states = [
        ("total", {"show_total_time": True, "show_work_time": False}, 0.0),
        ("both", {"show_total_time": True, "show_work_time": True}, 0.35),
        ("warn", {"show_total_time": True, "show_work_time": True}, 0.61),
    ]
    tiles = []
    for _name, overrides, percent in states:
        state_cfg = Config(dict(cfg.data))
        for key, value in overrides.items():
            state_cfg[key] = value
        work = worklog_for(state_cfg, work_percent=percent * 100)
        hud = TimeBarsHUD(state_cfg, work)
        hud.place_on(QRect(0, 0, 100, 100))
        hud.refresh()
        hud.hide()
        app.processEvents()
        tiles.append(hud.grab())
        hud.close()

    pad = 16
    logical = [
        (tile, tile.width() / (tile.devicePixelRatio() or 1.0),
         tile.height() / (tile.devicePixelRatio() or 1.0))
        for tile in tiles
    ]
    height = max(h for _, _, h in logical) + pad * 2
    width = sum(w for _, w, _ in logical) + pad * (len(logical) + 1)
    pixmap, painter = canvas(round(width), round(height))
    x = float(pad)
    for tile, w, _ in logical:
        painter.drawPixmap(QPointF(x, pad), tile)
        x += w + pad
    painter.end()
    pixmap.save(str(out))
    print(f"已生成 {out}，三档逻辑尺寸 {[round(w) for _, w, _ in logical]}")


def preview_panel(app, cfg, out: Path) -> None:
    """工作进度面板：42 / 100。"""
    panel_cfg = Config(dict(cfg.data))
    panel_cfg["task_count"] = 42
    panel_cfg["task_goal"] = 100
    panel_work = WorkLog(panel_cfg)
    panel_work.cfg["task_count"] = 42
    panel = WorkProgressPanel(panel_cfg, panel_work)
    panel.show_at(QPoint(120, 120))
    QTest.qWait(120)
    panel.hide()
    pixmap, painter = canvas(320, 170)
    paste(painter, panel, QPoint(30, 30))
    painter.end()
    pixmap.save(str(out))
    print(f"已生成 {out}")


def preview_settings(app, cfg, out: Path) -> None:
    """设置对话框：确认新分组没把版面挤坏。"""
    from settings_dialog import SettingsDialog

    dialog = SettingsDialog(cfg)
    dialog.show()
    app.processEvents()
    pixmap = dialog.grab()
    pixmap.save(str(out))
    print(f"已生成 {out}（逻辑尺寸 {dialog.width()}x{dialog.height()}）")
    dialog.close()


def main() -> int:
    app = QApplication([])
    cfg = Config.load()
    out_dir = ROOT / "tools"

    preview_scene(app, cfg, out_dir / "preview_ui.png")
    preview_hud_states(app, cfg, out_dir / "preview_hud.png")
    preview_panel(app, cfg, out_dir / "preview_panel.png")
    preview_settings(app, cfg, out_dir / "preview_settings.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
