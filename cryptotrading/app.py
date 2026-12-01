# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""应用入口：创建 QApplication、加载配置与主题、运行 qasync 事件循环。"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication


DEFAULT_ACCENT = "#d4a20a"   # 品牌金（深色）；浅色见 ui/theme/accent.py


def create_app(argv=None) -> QApplication:
    # 任务栏图标：AppUserModelID 须在创建 QApplication 之前设置
    from .ui.win_icon import set_app_user_model_id
    set_app_user_model_id()
    app = QApplication.instance() or QApplication(argv or sys.argv)
    from . import APP_NAME, app_icon
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    # F17t 兜底：Windows 原生标题栏随深浅主题变暗（非 Windows 跳过）
    from .ui.win_titlebar import install as install_dark_titlebar
    install_dark_titlebar(app)
    from .ui.theme.buttons import install as install_buttons
    install_buttons(app)
    return app


def create_window():
    from qfluentwidgets import setTheme, setThemeColor
    from .config import load_config
    from . import startup_log
    from .ui.main_window import MainWindow
    startup_log.mark("导入主窗口模块")

    cfg = load_config()
    from .i18n import set_language
    set_language(cfg.get(cfg.language))
    setTheme(cfg.get(cfg.themeMode))
    from .ui.theme.accent import ACCENT_DARK, apply_brand_accent, brand_accent, is_brand_or_default
    from qfluentwidgets import isDarkTheme
    cfg.themeColor.defaultValue = QColor(ACCENT_DARK)    # 设置页“默认颜色”也指向品牌金
    if is_brand_or_default(cfg.themeColor.value):        # 未自定义：按深浅主题用品牌金（与应用图标一致）
        setThemeColor(brand_accent(isDarkTheme()), save=False)
    else:
        setThemeColor(cfg.get(cfg.themeColor), save=False)
    return MainWindow()


def center_window(window) -> None:
    """F25a：把窗口移到当前屏幕（鼠标所在屏，否则主屏）可用区域正中；尺寸过大则收缩。"""
    from PySide6.QtGui import QCursor, QGuiApplication
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    if screen is None:
        return
    area = screen.availableGeometry()
    w = min(window.width(), area.width())
    h = min(window.height(), area.height())
    if (w, h) != (window.width(), window.height()):
        window.resize(w, h)
    window.move(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cryptotrading")
    parser.add_argument("--smoke", type=float, default=0,
                        help="冒烟测试：启动后 N 秒自动退出")
    args, _ = parser.parse_known_args(argv)

    from . import crash, startup_log
    startup_log.mark("main() 开始")
    crash.install()   # 无控制台运行时也能留下错误日志（data/logs/crash.log、fault.log）
    try:
        import qasync

        from .config import config_dir
        config_dir()  # F17r：启动即完成旧配置目录迁移（~/.cryptoview → ~/.cryptotrading）
        app = create_app()
        startup_log.mark("创建 QApplication")
        loop = qasync.QEventLoop(app)
        asyncio.set_event_loop(loop)
        splash = None
        if not args.smoke and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            from .ui.splash import show_splash
            splash = show_splash()
            startup_log.mark("显示启动画面")
        window = create_window()
        startup_log.mark("创建主窗口")
        center_window(window)
        window.show()
        if splash is not None:
            splash.finish(window)
        if not args.smoke and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            from .ui.disclaimer_dialog import ensure_disclaimer
            if not ensure_disclaimer(window):   # F26e：拒绝免责声明则退出
                return 0
            from .ui.update_notifier import schedule_startup_check
            schedule_startup_check(window)   # F26f：10 秒后后台检查更新
        startup_log.mark("主窗口显示")
        QTimer.singleShot(0, lambda: (startup_log.mark("首个事件循环"), startup_log.flush_marks()))
        _wd = startup_log.StallWatchdog()
        _wd.start()
        app._stall_watchdog = _wd
        app.aboutToQuit.connect(_wd.stop)
    except Exception:
        text = crash.write_crash(*sys.exc_info())
        crash.show_crash_dialog(text, fatal=True)
        return 1
    if args.smoke:
        QTimer.singleShot(int(args.smoke * 1000), app.quit)
    with loop:
        loop.run_until_complete(_wait_quit(app))
    return 0


async def _wait_quit(app: QApplication):
    fut = asyncio.get_event_loop().create_future()
    app.aboutToQuit.connect(lambda: fut.done() or fut.set_result(None))
    await fut
