"""配置读写与路径常量。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from phrases import DEFAULT_LINES, DEFAULT_PROGRESS_LINES, DEFAULT_STARTUP_LINE

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
ASSETS_DIR = ROOT / "assets"
TRAY_IMAGE = ASSETS_DIR / "orca.png"

# 默认立绘：assets/ 下的文件名。想换回虎鲸娘就把配置里的 pet_image
# 改成 "orca_girl.png"（设置界面里也能直接选）。
DEFAULT_PET_IMAGE = "orca.png"
FALLBACK_PET_IMAGE = "orca_girl.png"

# 缩放基准：pet_scale = 1.0 时桌宠在屏幕上有多高（像素）。
# 素材本身是 1024px 级别的高清图，直接按原始分辨率显示会有半个屏幕那么大，
# 所以统一以这个尺寸为基准按比例换算，素材再大也不会影响默认观感。
BASE_PET_HEIGHT = 260

# 气泡基准宽度：bubble_scale = 1.0 时文字区最宽多少像素。
# 气泡是程序画的，这个值只决定「什么时候开始换行」，不再决定位图大小。
BASE_BUBBLE_WIDTH = 220

# 桌宠旁边的进度条可以贴在哪边
HUD_POSITIONS = ("bottom", "left", "right")

DEFAULTS: Dict[str, Any] = {
    # 桌宠
    "pet_image": DEFAULT_PET_IMAGE,
    "pet_scale": 1.0,
    "pet_position": None,          # [x, y]，None 表示默认右下角
    "always_on_top": True,
    "pixel_perfect_hit": True,     # 全透明处鼠标穿透，只点得中角色
    # 双击摇摆
    "sway_amplitude": 10.0,        # 最大倾斜角度（度）
    "sway_duration": 0.70,         # 一次摇摆持续多少秒
    "sway_cycles": 3.0,            # 来回摆动几次
    "double_click_window_ms": 300,  # 多久内的第二次点击算双击
    # 气泡（全部由程序绘制，不再读图片素材）
    "bubble_scale": 0.8,
    "bubble_gap": 0.10,            # 气泡尾巴压住头顶的比例
    "bubble_duration": 4.0,        # 单条气泡显示秒数
    "bubble_interval_min": 20.0,   # 随机说话间隔（秒）
    "bubble_interval_max": 45.0,
    "startup_greeting": True,      # 启动时打招呼
    "startup_line": DEFAULT_STARTUP_LINE,
    "end_work_line": "辛苦了",
    "rest_line": "！请休息！",
    "task_line": "任务 +1（{count}/{goal}）",
    "task_full_line": "今天 {goal} 个任务满了，歇会儿吧",
    "bubble_lines": list(DEFAULT_LINES),
    "click_to_speak": True,        # 点击桌宠说话
    # 时长与进度（程序绘制的进度条）
    "show_total_time": True,       # 总时长（蓝条）：一天过去多少
    "show_work_time": True,        # 工作时长（紫条）：打开即开始计时
    "hud_position": "bottom",      # bottom / left / right
    "hud_scale": 1.0,
    "work_start_hour": 8,          # 工作时段起点（22 点表示跨夜）
    "work_end_hour": 20,           # 工作时段终点
    "work_warning_percent": 60.0,  # 工作时长超过这个百分比就变红警告
    "task_goal": 100,              # 工作进度满格需要的任务数
    "work_day": "",                # 以下 5 项是运行时状态，程序自己维护
    "work_seconds": 0.0,
    "work_warned": False,
    "task_day": "",
    "task_count": 0,
    "day_progress_bubbles": True,  # 偶尔用气泡播报今天过去多少
    "day_progress_lines": list(DEFAULT_PROGRESS_LINES),
    # 系统
    "autostart": False,
}


class Config:
    def __init__(self, data: Optional[Dict[str, Any]] = None) -> None:
        self.data: Dict[str, Any] = dict(DEFAULTS)
        if data:
            self.data.update(data)

    @classmethod
    def load(cls) -> "Config":
        if not CONFIG_PATH.exists():
            return cls()
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"[配置] 读取失败，改用默认值：{exc}")
            return cls()
        if not isinstance(raw, dict):
            print("[配置] 内容不是对象，改用默认值")
            return cls()
        return cls(raw)

    def save(self) -> None:
        try:
            CONFIG_PATH.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"[配置] 保存失败：{exc}")

    def reset(self) -> None:
        self.data = dict(DEFAULTS)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)


def pet_image_path(cfg: Optional["Config"] = None) -> Path:
    """当前该用哪张立绘。配置里的文件不存在时自动退回默认素材。"""
    name = cfg.get("pet_image") if cfg is not None else None
    candidate = ASSETS_DIR / (name or DEFAULT_PET_IMAGE)
    if candidate.exists():
        return candidate
    fallback = ASSETS_DIR / FALLBACK_PET_IMAGE
    return fallback if fallback.exists() else candidate


def pet_images() -> List[Path]:
    """assets/ 根目录下可用的立绘。"""
    if not ASSETS_DIR.is_dir():
        return []
    return sorted(p for p in ASSETS_DIR.glob("*.png") if p.is_file())


def bubble_lines(cfg: "Config") -> List[str]:
    """随机轮播用的台词（已过滤空行）。配置里清空了就退回内置默认台词。"""
    lines = cfg.get("bubble_lines")
    if not isinstance(lines, list):
        lines = list(DEFAULT_LINES)
    cleaned = [str(line).strip() for line in lines if str(line).strip()]
    return cleaned or list(DEFAULT_LINES)


def progress_lines(cfg: "Config") -> List[str]:
    """带时间进度的台词（已过滤空行）。"""
    lines = cfg.get("day_progress_lines")
    if not isinstance(lines, list):
        lines = list(DEFAULT_PROGRESS_LINES)
    cleaned = [str(line).strip() for line in lines if str(line).strip()]
    return cleaned or list(DEFAULT_PROGRESS_LINES)


def _line(cfg: "Config", key: str, default: str) -> str:
    value = str(cfg.get(key) or "").strip()
    return value or default


def startup_line(cfg: "Config") -> str:
    return _line(cfg, "startup_line", DEFAULT_STARTUP_LINE)


def end_work_line(cfg: "Config") -> str:
    """20:00 到点 / 晚上打开桌宠时说的一句。"""
    return _line(cfg, "end_work_line", "辛苦了")


def rest_line(cfg: "Config") -> str:
    """工作时长超过警告阈值时的那句。"""
    return _line(cfg, "rest_line", "！请休息！")


def task_line(cfg: "Config") -> str:
    """任务 +1 的反馈台词，可用 {count} / {goal}。"""
    return _line(cfg, "task_line", "任务 +1（{count}/{goal}）")


def task_full_line(cfg: "Config") -> str:
    """任务满格时的台词，可用 {goal}。"""
    return _line(cfg, "task_full_line", "今天 {goal} 个任务满了，歇会儿吧")
