"""快速自检：把窗口建出来、量关键数值、模拟拖拽/单击/双击/三击、跑一遍摇摆动画。

改完代码后跑一下，能在几秒内发现导入错误、素材缺失、尺寸异常、点击区域失效、
单击被误判成双击、气泡画不出来、今天的百分比算错、工作计时口径不对之类的问题：

    .venv\\Scripts\\python.exe tools\\selftest.py
"""

from __future__ import annotations

import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from bubble import BubbleWindow  # noqa: E402
from config import BASE_BUBBLE_WIDTH, BASE_PET_HEIGHT, Config, pet_image_path  # noqa: E402
from dayclock import TimeBarsHUD, day_percent, day_progress  # noqa: E402
from panels import WorkProgressPanel  # noqa: E402
from pet import PetWindow  # noqa: E402
from phrases import format_line  # noqa: E402
from settings_dialog import SettingsDialog  # noqa: E402
from tray import PetTray  # noqa: E402
from worklog import (  # noqa: E402
    WorkLog,
    day_key,
    in_work_window,
    work_span_seconds,
)


def mouse_event(
    kind, local: QPoint, global_pos: QPoint, held: bool, button=Qt.LeftButton
) -> QMouseEvent:
    buttons = button if held else Qt.NoButton
    return QMouseEvent(
        kind,
        QPointF(local),
        QPointF(global_pos),
        button,
        buttons,
        Qt.NoModifier,
    )


def send(widget, kind, start: QPoint, delta: QPoint = QPoint(0, 0), button=Qt.LeftButton) -> None:
    # 只有松开是「没按住」，移动和按下都要带上按键，否则拖拽逻辑收不到
    held = kind != QEvent.MouseButtonRelease
    QApplication.sendEvent(
        widget,
        mouse_event(kind, QPoint(8, 8), start + QPoint(8, 8) + delta, held, button),
    )


def simulate_drag(widget, start: QPoint, delta: QPoint) -> QPoint:
    """按下 → 移动 → 松开，返回最终位置。"""
    widget.move(start)
    send(widget, QEvent.MouseButtonPress, start)
    send(widget, QEvent.MouseMove, start, delta)
    send(widget, QEvent.MouseButtonRelease, start, delta)
    return widget.pos()


def click_sequence(widget, start: QPoint, times: int) -> None:
    """模拟连点：第 1 下 press，第 2 下 Qt 发的是 DblClick，第 3 下又回 press。"""
    for index in range(times):
        kind = QEvent.MouseButtonDblClick if index == 1 else QEvent.MouseButtonPress
        send(widget, kind, start)
        send(widget, QEvent.MouseButtonRelease, start)


def wait(ms: int) -> None:
    """处理事件若干毫秒，让定时器和动画真正跑起来。"""
    QTest.qWait(ms)


def alpha_at(pixmap, x: int, y: int) -> int:
    """取某点（逻辑坐标）的 alpha（0~255），用来确认「某个位置确实画了东西」。

    grab() 出来的位图带 devicePixelRatio（高分屏是 2 倍），所以取样前先换算。
    """
    image = pixmap.toImage().convertToFormat(QImage.Format_ARGB32)
    dpr = pixmap.devicePixelRatio() or 1.0
    x = int(round(x * dpr))
    y = int(round(y * dpr))
    x = max(0, min(image.width() - 1, x))
    y = max(0, min(image.height() - 1, y))
    return (image.pixel(x, y) >> 24) & 0xFF


def has_ink(pixmap, x0: int, y0: int, x1: int, y1: int) -> bool:
    """一块区域里有没有不透明的墨迹（文字/线条）。"""
    image = pixmap.toImage().convertToFormat(QImage.Format_ARGB32)
    dpr = pixmap.devicePixelRatio() or 1.0
    left, right = int(x0 * dpr), int(x1 * dpr)
    top, bottom = int(y0 * dpr), int(y1 * dpr)
    left, right = max(0, left), min(image.width(), right)
    top, bottom = max(0, top), min(image.height(), bottom)
    for y in range(top, bottom):
        for x in range(left, right):
            if (image.pixel(x, y) >> 24) & 0xFF:
                return True
    return False


def main() -> int:
    # 中文 Windows 的控制台是 GBK，打印勾号之类的字符会抛 UnicodeEncodeError；
    # 这里只把无法编码的字符替换掉，不让自检本身因为一行日志挂掉。
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

    app = QApplication([])
    cfg = Config.load()
    problems: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            problems.append(message)

    image = pet_image_path(cfg)
    print(f"[素材] 当前立绘：{image.name}")
    check(image.exists(), f"立绘不存在：{image}")

    # ================= 时间进度算法 =================
    midnight = datetime(2026, 1, 1, 0, 0, 0)
    noon = datetime(2026, 1, 1, 12, 0, 0)
    evening = datetime(2026, 1, 1, 18, 0, 0)
    print(
        f"[总时长] 00:00={day_progress(midnight):.4f} 12:00={day_progress(noon):.4f}"
        f" 18:00={day_progress(evening):.4f}，现在 {day_percent()}%"
    )
    check(abs(day_progress(midnight)) < 1e-9, "00:00 不是 0%")
    check(abs(day_progress(noon) - 0.5) < 1e-9, "12:00 不是 50%")
    check(abs(day_progress(evening) - 0.75) < 1e-9, "18:00 不是 75%")
    check(day_percent(datetime(2026, 1, 1, 23, 59, 59)) == 99, "23:59 应停在 99%，不该跳到 100")

    rendered = format_line("今天已经过去 {percent}% 了", 62)
    check(rendered == "今天已经过去 62% 了", f"进度占位符替换失败：{rendered}")
    broken = "{precent} 写错了"
    check(format_line(broken, 10) == broken, "占位符写错时应该原样显示，不该崩")

    # ================= 工作计时 =================
    check(abs(work_span_seconds(Config({})) - 12 * 3600) < 1e-6, "工作时段总长不是 12 小时")
    check(
        not in_work_window(datetime(2026, 1, 5, 7, 59), 8, 20),
        "07:59 不该算在工作时段里",
    )
    check(in_work_window(datetime(2026, 1, 5, 8, 0), 8, 20), "08:00 应该开始算工作时段")
    check(
        in_work_window(datetime(2026, 1, 5, 19, 59), 8, 20),
        "19:59 应该还在工作时段",
    )
    check(
        not in_work_window(datetime(2026, 1, 5, 20, 0), 8, 20),
        "20:00 应该停止统计",
    )

    # --- 8 点前不计时，8 点整发 work_start ---
    w_cfg = Config({"work_day": "", "work_seconds": 0.0, "task_day": "", "task_count": 0})
    work = WorkLog(w_cfg)
    t = datetime(2026, 1, 5, 7, 59, 58)
    work.tick(t)
    work.tick(t + timedelta(seconds=1))
    check(work.work_seconds() == 0, "8 点前不应该累计工作时长")
    events = work.tick(t + timedelta(seconds=2))  # 08:00:00
    print(f"[工作] 08:00 事件 {events}，累计 {work.work_seconds():.0f} 秒")
    check("work_start" in events, "8 点整没有发出「开始工作吧」事件")
    check(work.work_seconds() > 0, "8 点后没有开始累计工作时长")

    # --- 累计 10 分钟，百分比按 12 小时算 ---
    base = datetime(2026, 1, 5, 8, 0, 0)
    for i in range(1, 601):
        work.tick(base + timedelta(seconds=i))
    seconds = work.work_seconds()
    expected = seconds / (12 * 3600) * 100
    print(f"[工作] 8:00 后累计 {seconds:.0f} 秒，{work.work_percent():.2f}%（应为 {expected:.2f}%）")
    check(550 < seconds < 650, f"10 分钟应累计约 600 秒，实际 {seconds:.0f}")
    check(abs(work.work_percent() - expected) < 1e-6, "工作时长百分比口径不对")

    # --- 20:00 自动停止 ---
    w_stop = WorkLog(Config({"work_day": "", "work_seconds": 0.0}))
    w_stop.tick(datetime(2026, 1, 5, 19, 59, 57))
    w_stop.tick(datetime(2026, 1, 5, 19, 59, 58))
    events = w_stop.tick(datetime(2026, 1, 5, 20, 0, 0))
    stopped_at = w_stop.work_seconds()
    print(f"[工作] 20:00 事件 {events}，停在 {stopped_at:.0f} 秒")
    check("work_end" in events, "20 点没有发出「辛苦了」事件")
    check(stopped_at > 0, "20 点前应该已经累计了一点工作时长")
    w_stop.tick(datetime(2026, 1, 5, 20, 0, 5))
    w_stop.tick(datetime(2026, 1, 5, 20, 30, 0))
    check(w_stop.work_seconds() == stopped_at, "20 点之后还在继续计时")

    # --- 60% 警告 ---
    w_warn = WorkLog(Config({"work_day": "", "work_seconds": 0.0, "work_warned": False}))
    w_warn.tick(datetime(2026, 1, 5, 9, 0, 0))
    w_warn.cfg["work_seconds"] = 12 * 3600 * 0.60 - 1
    events = w_warn.tick(datetime(2026, 1, 5, 9, 0, 1))
    print(f"[工作] 到 60% 事件 {events}，{w_warn.work_percent():.2f}%")
    check("work_warning" in events, "工作时长到 60% 没有发出警告")
    check(w_warn.over_warning(), "超过 60% 后 over_warning() 应为真")
    check(
        "work_warning" not in w_warn.tick(datetime(2026, 1, 5, 9, 0, 2)),
        "警告只应该发一次，不该每秒都发",
    )

    # --- 00:00 跨天清零 ---
    today = datetime.now()
    w_day = WorkLog(
        Config(
            {
                "work_day": day_key(today),
                "work_seconds": 1000.0,
                "task_day": day_key(today),
                "task_count": 7,
                "task_goal": 100,
            }
        )
    )
    w_day.tick(today)
    tomorrow = today + timedelta(days=1)
    next_midnight = tomorrow.replace(hour=0, minute=0, second=1, microsecond=0)
    events = w_day.tick(next_midnight)
    print(f"[工作] 跨天事件 {events}，时长 {w_day.work_seconds():.0f}，任务 {w_day.task_count()}")
    check("new_day" in events, "跨天没有发出 new_day 事件")
    check(w_day.work_seconds() == 0, "00:00 之后工作时长没有清零")
    check(w_day.task_count() == 0, "00:00 之后任务数没有清零")

    # --- 开关关掉就停止计时 ---
    w_off = WorkLog(
        Config({"work_day": "", "work_seconds": 0.0, "show_work_time": False})
    )
    w_off.tick(datetime(2026, 1, 5, 9, 0, 0))
    w_off.tick(datetime(2026, 1, 5, 9, 0, 1))
    check(w_off.work_seconds() == 0, "关掉工作时长开关后仍在计时")

    # --- 任务 +1 与满格 ---
    w_task = WorkLog(Config({"task_goal": 3, "task_day": "", "task_count": 0}))
    counts = [w_task.add_task() for _ in range(4)]
    print(f"[任务] 连加四次 -> {counts}")
    check([c for c, _ in counts] == [1, 2, 3, 3], "任务计数不对")
    check([added for _, added in counts] == [True, True, True, False], "满格后不应该再加")

    # ================= 桌宠窗口 =================
    started = time.perf_counter()
    pet = PetWindow(cfg)
    cost_ms = (time.perf_counter() - started) * 1000
    region = pet.mask()
    rects = region.rectCount() if hasattr(region, "rectCount") else -1
    image_w, image_h = pet.image_size()
    expected_h = round(BASE_PET_HEIGHT * float(cfg["pet_scale"]))
    print(f"[桌宠] 立绘 {image_w}x{image_h}，窗口 {pet.width()}x{pet.height()}，"
          f"构建 {cost_ms:.0f} ms，点击区域 {rects} 个矩形")
    check(pet.width() > 0 and pet.height() > 0, "桌宠窗口尺寸异常")
    check(abs(image_h - expected_h) <= 2, f"立绘高度 {image_h} 与预期 {expected_h} 不符")
    check(pet.width() > image_w and pet.height() > image_h, "窗口没有为摇摆留出内边距")
    check(not cfg["pixel_perfect_hit"] or rects > 0, "点击区域是空的（mask 生成失败）")
    check(cost_ms < 3000, f"窗口构建耗时过长（{cost_ms:.0f} ms）")

    pet.restore_position()
    screen = QApplication.primaryScreen().availableGeometry()
    check(screen.contains(pet.geometry().center()), f"初始位置 {pet.pos()} 跑到屏幕外了")
    print(f"[桌宠] 初始位置 {pet.pos()}（屏幕可用区 {screen.width()}x{screen.height()}）")

    clicks: list[int] = []
    doubles: list[int] = []
    triples: list[int] = []
    drags: list[int] = []
    pet.clicked.connect(lambda: clicks.append(1))
    pet.double_clicked.connect(lambda: doubles.append(1))
    pet.triple_clicked.connect(lambda: triples.append(1))
    pet.moved.connect(lambda _: drags.append(1))

    # --- 拖拽 ---
    before = QPoint(300, 300)
    after = simulate_drag(pet, before, QPoint(90, 60))
    print(f"[拖拽] {before} + (90,60) -> {after}")
    check(after == before + QPoint(90, 60), "拖拽位移不正确")
    check(len(drags) == 1, "拖拽结束没有发出 moved 信号")

    # --- 单击（松开后要等过双击窗口才兑现）---
    window_ms = int(cfg["double_click_window_ms"])
    simulate_drag(pet, QPoint(320, 320), QPoint(0, 0))
    check(len(clicks) == 0, "单击不该立刻触发 clicked（应该先等双击窗口）")
    wait(window_ms + 120)
    print(f"[单击] clicked {len(clicks)} 次，drags {len(drags)} 次")
    check(len(clicks) == 1, "单击没有触发 clicked 信号")
    check(len(drags) == 1, "原地点击被误判成了拖拽")
    check(len(doubles) == 0, "单击被误判成了双击")
    check(len(triples) == 0, "单击被误判成了三击")

    # --- 双击（Qt 第二次按下发的是 DblClick 事件）---
    start = QPoint(340, 340)
    pet.move(start)
    send(pet, QEvent.MouseButtonPress, start)
    send(pet, QEvent.MouseButtonRelease, start)
    send(pet, QEvent.MouseButtonDblClick, start)
    send(pet, QEvent.MouseButtonRelease, start)
    wait(window_ms + 160)
    print(f"[双击] double {len(doubles)} 次，clicked 仍为 {len(clicks)} 次，triple {len(triples)} 次")
    check(len(doubles) == 1, "双击没有触发 double_clicked 信号")
    check(len(clicks) == 1, "双击额外冒出了一次单击（会多弹一个气泡）")
    check(len(triples) == 0, "双击被误判成了三击")

    # --- 三击（两次点完还要看第三下，不能提前摇摆）---
    wait(500)  # 隔开上一串连点，免得算进同一条点击链
    start = QPoint(360, 340)
    pet.move(start)
    click_sequence(pet, start, 3)
    wait(window_ms + 160)
    print(f"[三击] triple {len(triples)} 次，double {len(doubles)} 次，clicked {len(clicks)} 次")
    check(len(triples) == 1, "三击没有触发 triple_clicked 信号")
    check(len(doubles) == 1, "三击不该额外触发挥摆")
    check(len(clicks) == 1, "三击不该额外冒单击气泡")

    # --- 摇摆动画 ---
    pet.stop_sway()
    pet.sway()
    check(pet.is_swaying(), "sway() 之后没有进入摇摆状态")
    if cfg["pixel_perfect_hit"]:
        check(pet.mask().isEmpty(), "摇摆期间没有撤掉点击区域（旋转的像素会被裁掉）")

    amplitude = float(cfg["sway_amplitude"])
    peak = 0.0
    total_ms = int(float(cfg["sway_duration"]) * 1000)
    for _ in range(total_ms // 10 + 25):
        wait(10)
        peak = max(peak, abs(pet.sway_angle()))
    print(f"[摇摆] 峰值 {peak:.1f}°（配置 {amplitude}°），耗时约 {total_ms} ms")
    check(peak > amplitude * 0.8, f"摇摆幅度只有 {peak:.1f}°，动画可能没跑起来")
    check(peak <= amplitude * 1.02 + 0.1, f"摇摆幅度 {peak:.1f}° 明显超过了配置上限")
    check(not pet.is_swaying(), "摇摆结束后状态没有复位")
    check(abs(pet.sway_angle()) < 0.01, "摇摆结束后角度没有归零")
    if cfg["pixel_perfect_hit"]:
        check(not pet.mask().isEmpty(), "摇摆结束后点击区域没有恢复")

    # --- 摆到最大角度时不能被窗口边缘裁掉 ---
    pet.clearMask()  # 摇摆期间本来就会撤掉 mask，这里对齐真实渲染状态
    pet.preview_sway(pet.peak_progress())
    app.processEvents()
    frame = pet.grab().toImage().convertToFormat(QImage.Format_ARGB32)
    fw, fh = frame.width(), frame.height()
    edge = 0
    for x in range(fw):
        edge += bool((frame.pixel(x, 0) >> 24) & 0xFF)
        edge += bool((frame.pixel(x, fh - 1) >> 24) & 0xFF)
    for y in range(fh):
        edge += bool((frame.pixel(0, y) >> 24) & 0xFF)
        edge += bool((frame.pixel(fw - 1, y) >> 24) & 0xFF)
    print(f"[裁剪] 摆到 {pet.sway_angle():.1f}° 时贴边不透明像素 {edge} 个（应为 0）")
    check(edge == 0, f"摇摆到最大角度时有 {edge} 个像素被窗口边缘裁掉")
    pet.preview_sway(0.0)
    pet.reload()

    # --- 换立绘 ---
    original_image = str(cfg.get("pet_image") or "")
    for path in sorted(ROOT.joinpath("assets").glob("*.png")):
        pet.set_pet_image(path.name)
        app.processEvents()
        w, h = pet.image_size()
        print(f"[立绘] {path.name} -> 立绘 {w}x{h}，窗口 {pet.width()}x{pet.height()}")
        check(w > 0 and h > 0, f"{path.name} 加载后尺寸异常")
    pet.set_pet_image(original_image)
    pet.reload()

    # ================= 文字气泡 =================
    pet.restore_position()
    pet.show()
    app.processEvents()
    anchor = pet.frameGeometry()

    bubble = BubbleWindow(cfg)
    bubble.show_text("开始工作吧！", anchor)
    wait(300)
    short_w, short_h = bubble.width(), bubble.height()
    print(f"[气泡] 短句 -> {short_w}x{short_h} @ {bubble.pos()}，尾巴朝下={bubble.tail_down()}")
    check(bubble.isVisible(), "文字气泡没有显示出来")
    check(short_w > 0 and short_h > 0, "文字气泡尺寸异常")
    check(bubble.text() == "开始工作吧！", "气泡没有记住要显示的文案")
    check(abs(bubble.windowOpacity() - 1.0) < 0.05, "气泡淡入没有到位")
    check(bubble.tail_down(), "桌宠头顶有空间时，气泡应该在上面（尾巴朝下）")
    check(
        bubble.geometry().bottom() >= anchor.top() - 30,
        "气泡位置不对（没有贴在桌宠头顶）",
    )

    shot = bubble.grab()
    check(has_ink(shot, 0, 0, bubble.width(), bubble.height()), "气泡整张是空的（没画出来）")
    check(
        alpha_at(shot, int(bubble._tail_x), bubble.height() - 1) > 0,
        "气泡尾巴没画出来（尾巴尖应该是像素）",
    )

    long_text = "这是一句很长很长很长很长很长很长很长很长很长很长很长很长的台词，用来检查换行"
    bubble.show_text(long_text, anchor)
    wait(120)
    scale = float(cfg["bubble_scale"])
    max_w = round(BASE_BUBBLE_WIDTH * scale) + 2 * round(13 * scale) + 8
    print(f"[气泡] 长句 -> {bubble.width()}x{bubble.height()}（宽度上限约 {max_w}）")
    check(bubble.height() > short_h, "长台词没有换行（高度没变）")
    check(bubble.width() <= max_w, f"长台词把气泡撑太宽了：{bubble.width()} > {max_w}")

    # --- 头顶放不下时改到下方、尾巴朝上 ---
    top_anchor = QRect(anchor.x(), screen.top() - 40, anchor.width(), anchor.height())
    bubble.show_text("头顶没地方了", top_anchor)
    wait(120)
    print(f"[气泡] 贴屏幕顶端 -> @ {bubble.pos()}，尾巴朝下={bubble.tail_down()}，"
          f"底部 {bubble.geometry().bottom()}（屏幕底 {screen.bottom()}）")
    check(not bubble.tail_down(), "头顶放不下时气泡应该改到下方、尾巴朝上")
    check(bubble.geometry().top() >= screen.top(), "气泡还是被顶出了屏幕")
    check(bubble.geometry().bottom() <= screen.bottom() + 1, "气泡被底边切掉了")
    bubble.hide_now()

    # ================= 两条进度条 =================
    hud_cfg = Config(
        {
            "show_total_time": True,
            "show_work_time": True,
            "hud_position": "bottom",
            "work_day": "",
            "work_seconds": 0.0,
        }
    )
    hud_work = WorkLog(hud_cfg)
    hud = TimeBarsHUD(hud_cfg, hud_work)
    hud_anchor = QRect(600, 300, 114, 130)
    hud.place_on(hud_anchor)
    app.processEvents()
    print(f"[进度条] {hud.width()}x{hud.height()} @ {hud.pos()}，行={hud._rows}，"
          f"总时长 {hud.percent_of('total')}%，工作时长 {hud.percent_of('work')}%")
    check(hud.isVisible(), "两条进度条没有显示出来")
    check(hud._rows == ["total", "work"], "默认应该同时显示总时长和工作时长")
    check(hud.percent_of("total") == day_percent(), "总时长百分比和当前时间对不上")
    check(hud.width() > 60 and hud.height() > 30, "进度条尺寸异常")
    check(screen.contains(hud.geometry().center()), "进度条跑到屏幕外了")
    hud_shot = hud.grab()
    check(alpha_at(hud_shot, 3, hud.height() // 3) > 0, "进度条是空的（没画出来）")

    # --- 工作时长 10% / 61% ---
    hud_work.cfg["work_seconds"] = 12 * 3600 * 0.10
    hud.refresh()
    check(hud.percent_of("work") == 10, "工作时长 10% 显示不对")
    normal_h = hud.height()
    hud_work.cfg["work_seconds"] = 12 * 3600 * 0.61
    hud.refresh()
    app.processEvents()
    print(f"[进度条] 工作时长 {hud.percent_of('work')}%，警告行={hud._warn_shown}，"
          f"高度 {normal_h} -> {hud.height()}")
    check(hud._warn_shown, "超过 60% 没有进入警告状态")
    check(hud.height() > normal_h, "警告出现后没有给「！请休息！」留出位置")
    warn_shot = hud.grab()
    check(
        has_ink(warn_shot, 0, hud.height() - 16, hud.width(), hud.height()),
        "警告文字「！请休息！」没有画出来",
    )
    hud_work.cfg["work_seconds"] = 12 * 3600 * 0.10
    hud.refresh()

    # --- 关掉一条腿、位置 ---
    hud_cfg_one = Config({"show_total_time": False, "show_work_time": True})
    hud_one = TimeBarsHUD(hud_cfg_one, hud_work)
    hud_one.place_on(hud_anchor)
    app.processEvents()
    print(f"[进度条] 只显示工作时长 -> {hud_one.width()}x{hud_one.height()}，行={hud_one._rows}")
    check(hud_one._rows == ["work"], "关掉总时长后还剩多余的行")
    check(hud_one.height() < hud.height(), "只显示一条时高度没有减少")
    hud_one.hide()
    hud_one.close()

    hud_cfg_off = Config({"show_total_time": False, "show_work_time": False})
    hud_off = TimeBarsHUD(hud_cfg_off, hud_work)
    hud_off.place_on(hud_anchor)
    app.processEvents()
    print(f"[进度条] 两条都关 -> 可见={hud_off.isVisible()}")
    check(not hud_off.isVisible(), "两条都关掉后进度条还在")
    hud_off.hide()

    for mode, expect_left in (("left", True), ("right", False)):
        cfg_pos = Config({"hud_position": mode})
        probe = TimeBarsHUD(cfg_pos, hud_work)
        probe.place_on(hud_anchor)
        app.processEvents()
        on_left = probe.pos().x() < hud_anchor.left()
        print(f"[进度条] 位置={mode} -> x={probe.pos().x()}（锚点左 {hud_anchor.left()}）")
        check(on_left == expect_left, f"进度条位置 {mode} 贴错了边")
        probe.hide()
        probe.close()
        probe.deleteLater()

    # ================= 工作进度面板 =================
    panel = WorkProgressPanel(hud_cfg, hud_work)
    hud_work.cfg["task_count"] = 12
    hud_work.cfg["task_goal"] = 100
    panel.show_at(QPoint(700, 500))
    wait(120)
    print(f"[工作进度] 面板 {panel.width()}x{panel.height()} @ {panel.pos()}，"
          f"任务 {hud_work.task_count()}/{hud_work.task_goal()}")
    check(panel.isVisible(), "工作进度面板没有弹出来")
    check(panel.width() > 150 and panel.height() > 60, "工作进度面板尺寸异常")
    panel_shot = panel.grab()
    check(has_ink(panel_shot, 0, 0, panel.width(), panel.height()), "工作进度面板是空的")
    panel.hide()

    # ================= 设置界面 =================
    dialog = SettingsDialog(cfg)
    dialog.show()
    app.processEvents()
    print(f"[设置] 对话框 {dialog.width()}x{dialog.height()}，立绘选项 {dialog.pet_image.count()} 个")
    check(dialog.width() > 200 and dialog.height() > 200, "设置对话框尺寸异常")
    check(dialog.pet_image.count() > 0, "设置界面里没有可选的立绘")
    check(dialog.show_total_time.isChecked() == bool(cfg["show_total_time"]), "设置里的总时长开关不对")
    check(dialog.show_work_time.isChecked() == bool(cfg["show_work_time"]), "设置里的工作时长开关不对")
    check(dialog.hud_position.count() == 3, "设置里的进度条位置选项数量不对")
    check(dialog.work_start.value() == int(cfg["work_start_hour"]), "设置里的工作时段起点不对")
    dialog.close()

    # ================= 托盘 =================
    tray = PetTray()
    print(f"[托盘] 系统托盘可用：{tray.is_available()}")
    check(tray.is_available(), "系统托盘不可用")

    # ================= 端到端联动 =================
    import app as app_module  # noqa: PLC0415

    # 自检绝不碰注册表
    app_module.is_enabled = lambda: False
    app_module.set_enabled = lambda enabled: True
    pet_app = app_module.PetApp(app)
    # 自检绝不回写配置文件：模拟拖拽会触发 _on_pet_moved，那里面会 save()
    pet_app.cfg.save = lambda: None
    target = pet_app.pet
    target.clearMask()
    start = QPoint(200, 200)
    target.move(start)
    click_sequence(target, start, 2)
    wait(int(cfg["double_click_window_ms"]) + 160)
    print(f"[联动] 双击后 is_swaying = {target.is_swaying()}")
    check(target.is_swaying(), "双击没有触发摇摆（app 里的信号没接上）")
    target.stop_sway()
    wait(500)

    # --- 三击 -> 任务 +1 ---
    pet_app.work.cfg["task_count"] = 0
    pet_app.work.cfg["task_goal"] = 100
    before_count = pet_app.work.task_count()
    click_sequence(target, start, 3)
    wait(450)
    print(f"[联动] 三击后任务 {before_count} -> {pet_app.work.task_count()}，"
          f"气泡={pet_app.bubble.text()!r}")
    check(pet_app.work.task_count() == before_count + 1, "三击没有让任务 +1")
    check("任务 +1" in pet_app.bubble.text(), "任务 +1 后没有气泡反馈")
    pet_app.bubble.hide_now()

    # --- 文字气泡 + 托盘进度 ---
    target.show()
    app.processEvents()
    pet_app.speak(text="自检台词", force=True)
    app.processEvents()
    print(f"[联动] 气泡文案 = {pet_app.bubble.text()!r}，可见 {pet_app.bubble.isVisible()}")
    check(pet_app.bubble.text() == "自检台词", "speak(text=...) 没有把文案送进气泡")
    check(pet_app.bubble.isVisible(), "speak() 之后气泡没显示")

    pet_app._refresh_tray_progress()
    tray_text = pet_app.tray._progress_action.text()
    print(f"[联动] 托盘信息行 = {tray_text!r}")
    check("总时长" in tray_text and "工作时长" in tray_text and "任务" in tray_text,
          "托盘没有同时显示三条信息")
    pet_app.bubble.hide_now()

    # --- 问候语时机：8 点前不冒头，8 点 / 20 点各有各的台词 ---
    pet_app.bubble.hide_now()
    pet_app._greet_on_start(datetime(2026, 1, 5, 7, 30))
    print(f"[问候] 07:30 -> 气泡可见 {pet_app.bubble.isVisible()}")
    check(not pet_app.bubble.isVisible(), "8 点前不该冒出「开始工作吧」")
    pet_app._greet_on_start(datetime(2026, 1, 5, 8, 0))
    print(f"[问候] 08:00 -> {pet_app.bubble.text()!r}")
    check(pet_app.bubble.text() == "开始工作吧！", "8 点问候台词不对")
    pet_app.bubble.hide_now()
    pet_app._greet_on_start(datetime(2026, 1, 5, 20, 0))
    print(f"[问候] 20:00 -> {pet_app.bubble.text()!r}")
    check(pet_app.bubble.text() == "辛苦了", "20 点问候台词不对")
    pet_app.bubble.hide_now()

    # --- 跟随：桌宠移动，气泡和进度条一起走 ---
    target.show()
    app.processEvents()
    pet_app._place_hud()
    app.processEvents()
    pet_app.bubble.show_text("跟着走", target.frameGeometry())
    app.processEvents()

    signals: list[int] = []
    target.position_changed.connect(lambda: signals.append(1))
    before_bubble = pet_app.bubble.pos()
    before_hud = pet_app.hud.pos()
    target.move(target.pos() + QPoint(40, 25))
    app.processEvents()
    print(f"[跟随] position_changed {len(signals)} 次，气泡位移 "
          f"{(pet_app.bubble.pos() - before_bubble).toTuple()}，"
          f"进度条位移 {(pet_app.hud.pos() - before_hud).toTuple()}")
    check(len(signals) > 0, "桌宠移动时没有发出 position_changed 信号")
    check(pet_app.bubble.pos() == before_bubble + QPoint(40, 25), "气泡没有跟着桌宠走")
    check(pet_app.hud.pos() != before_hud, "进度条没有跟着桌宠走")

    pet_app.bubble.hide_now()
    pet_app.hud.hide()
    target.hide()

    # --- Alt+F4 只是把桌宠藏起来，气泡/进度条/面板必须一起消失 ---
    target.show()
    pet_app._place_hud()
    pet_app.bubble.show_text("藏好了", target.frameGeometry())
    pet_app.progress_panel.show_at(QPoint(700, 500))
    app.processEvents()
    check(pet_app.hud.isVisible(), "前置条件：进度条没显示出来")
    target.close()
    app.processEvents()
    print(f"[隐藏] Alt+F4 后 进度条={pet_app.hud.isVisible()}，"
          f"气泡={pet_app.bubble.isVisible()}，面板={pet_app.progress_panel.isVisible()}，"
          f"托盘勾选={pet_app.tray._show_action.isChecked()}")
    check(not pet_app.hud.isVisible(), "Alt+F4 后进度条还留在桌面上")
    check(not pet_app.bubble.isVisible(), "Alt+F4 后气泡还留在桌面上")
    check(not pet_app.progress_panel.isVisible(), "Alt+F4 后面板还留在桌面上")
    check(not pet_app.tray._show_action.isChecked(), "Alt+F4 后托盘还显示为勾选状态")

    pet_app.tray.hide()
    hud.hide()

    # --- 右键菜单：开关 / 工作进度 / 关闭小鲸鱼（放在最后，因为会走退出流程）---
    target.move(600, 500)
    target.show()
    app.processEvents()

    contexts: list = []
    target.context_requested.connect(lambda pos: contexts.append(pos))
    send(target, QEvent.MouseButtonPress, QPoint(600, 500), button=Qt.RightButton)
    app.processEvents()
    print(f"[右键] context_requested {len(contexts)} 次")
    check(len(contexts) == 1, "右键没有触发 context_requested")

    menu = pet_app._close_menu
    check(menu is not None, "右键没有建出菜单")
    if menu is not None:
        labels = [a.text() for a in menu.actions() if not a.isSeparator()]
        print(f"[右键] 菜单内容：{labels}")
        check(labels == ["开关", "工作进度", "关闭小鲸鱼"], f"菜单内容不对：{labels}")

        switches = pet_app._switch_menu
        check(switches is not None, "「开关」不是子菜单")
        if switches is not None:
            sub_labels = [a.text() for a in switches.actions()]
            print(f"[右键] 开关于项：{sub_labels}")
            check(sub_labels == ["总时长", "工作时长"], f"开关于项不对：{sub_labels}")

            switches.actions()[1].setChecked(False)  # 关掉工作时长
            app.processEvents()
            print(f"[右键] 关掉工作时长 -> 行={pet_app.hud._rows}，"
                  f"配置={pet_app.cfg['show_work_time']}")
            check(pet_app.cfg["show_work_time"] is False, "开关没有写回配置")
            check(pet_app.hud._rows == ["total"], "关掉工作时长后紫条没消失")
            switches.actions()[1].setChecked(True)
            app.processEvents()
            check(pet_app.cfg["show_work_time"] is True, "开关没没法重新打开")

        menu.actions()[1].trigger()  # 工作进度
        wait(200)
        print(f"[右键] 工作进度面板可见={pet_app.progress_panel.isVisible()}")
        check(pet_app.progress_panel.isVisible(), "点「工作进度」没有弹出面板")
        pet_app.progress_panel.hide()
        menu.hide()

        # 点「关闭小鲸鱼」应该真的退出：用一个假的 qapp 记录 quit()
        class _QappSpy:
            def __init__(self) -> None:
                self.quits = 0

            def quit(self) -> None:
                self.quits += 1

        spy = _QappSpy()
        pet_app.qapp = spy
        menu.actions()[-1].trigger()
        print(f"[右键] 点击后 quit() 调用 {spy.quits} 次")
        check(spy.quits == 1, "点击「关闭小鲸鱼」没有真正退出程序")

    assert pet and tray and bubble and hud and panel  # 防止被 gc
    print()
    if problems:
        print("发现问题：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
