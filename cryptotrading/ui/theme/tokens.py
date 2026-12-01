# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""设计令牌（F21a）：间距、圆角、字号、配色、动效时长。与 docs/design.md 一一对应；新页面一律从这里取值。"""
from __future__ import annotations

from dataclasses import dataclass

# ---- 间距：8px 栅格（4 仅用于紧凑内边距）----
SP_XS, SP_SM, SP_MD, SP_LG, SP_XL = 4, 8, 16, 24, 32
# ---- 圆角 ----
RADIUS_SM, RADIUS_MD, RADIUS_LG = 4, 8, 12
# ---- 字号层级（px）----
FS_CAPTION, FS_BODY, FS_BODY_L, FS_SUBTITLE, FS_TITLE, FS_DISPLAY = 12, 13, 14, 16, 20, 28
FONT_SIZES = (FS_CAPTION, FS_BODY, FS_BODY_L, FS_SUBTITLE, FS_TITLE, FS_DISPLAY)
# ---- 动效 ----
ANIM_FAST, ANIM_NORMAL = 150, 200
# ---- 控件尺寸 ----
ROW_H, TOOLBAR_H, BTN_H = 32, 40, 32
MONO_FAMILIES = ("Consolas", "SF Mono", "Menlo", "DejaVu Sans Mono", "monospace")
UP_GREEN, DOWN_RED = "#2ebd85", "#f6465d"  # 与行情/资产/策略页一致
ECHARTS_COLORS = ["#5470c6", "#91cc75", "#fac858", "#ee6666", "#73c0de",
                  "#3ba272", "#fc8452", "#9a60b4", "#ea7ccc"]


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str            # 页面底色
    card: str          # 卡片底色
    card_hover: str    # 卡片悬停
    border: str        # 描边
    divider: str       # 分隔线
    text: str          # 主文字（对比度 ≥ 4.5:1）
    text_sub: str      # 次级文字
    text_mute: str     # 弱化文字（仅用于非关键信息）
    accent: str        # 强调色（金色，与应用图标一致）
    accent_text: str   # 强调色上的文字
    success: str
    warning: str
    danger: str
    info: str
    skeleton: str      # 骨架块底色
    skeleton_hi: str   # 骨架高光
    shadow: str        # 卡片阴影（rgba）


DARK = Palette(
    name="dark", bg="#17181c", card="#1e1f24", card_hover="#25272d", border="#2e3037", divider="#2a2c33",
    text="#e6e8ee", text_sub="#a4a9b5", text_mute="#7d828e", accent="#f0b90b", accent_text="#1a1a1a",
    success=UP_GREEN, warning="#f0b90b", danger=DOWN_RED, info="#5b8def",
    skeleton="#2a2c33", skeleton_hi="#363943", shadow="rgba(0,0,0,0.35)")
LIGHT = Palette(
    name="light", bg="#f5f6f8", card="#ffffff", card_hover="#f8f9fb", border="#e3e6ec", divider="#eceef2",
    text="#1f2329", text_sub="#4e5560", text_mute="#6b7280", accent="#a06c00", accent_text="#ffffff",
    success="#0a7f55", warning="#946700", danger="#d92b45", info="#2f6bdc",
    skeleton="#eceef2", skeleton_hi="#f8f9fb", shadow="rgba(16,24,40,0.08)")


def is_dark() -> bool:
    try:
        from qfluentwidgets import isDarkTheme
        return bool(isDarkTheme())
    except Exception:
        return True


def palette(dark: bool | None = None) -> Palette:
    return DARK if (is_dark() if dark is None else dark) else LIGHT


def updown_colors(dark: bool | None = None) -> tuple[str, str]:
    """(涨色, 跌色)，跟随设置“绿涨红跌/红涨绿跌”与深浅主题。"""
    try:
        from ...config.config import cfg
        green_up = bool(cfg.upColorGreen.value)
    except Exception:
        green_up = True
    # 浅色底上用更深的涨跌色以满足对比度 ≥ 4.5:1
    g, r = (UP_GREEN, DOWN_RED) if palette(dark).name == "dark" else (LIGHT.success, LIGHT.danger)
    return (g, r) if green_up else (r, g)


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG 对比度（#rrggbb）。"""
    def lum(h: str) -> float:
        h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = lum(fg), lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)
