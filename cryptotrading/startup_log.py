# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""启动耗时记录：data/logs/startup.log。

- mark(name)：记录启动各阶段距“进程创建”的耗时（Windows 用 GetProcessTimes，含 exe 引导/解包时间）。
- 窗口显示后启动看门狗线程：前 N 秒内主线程卡住超过阈值，就把主线程当时的调用栈写入日志，
  便于定位“界面卡住”的具体代码。仅写本地文件，不联网。
"""
from __future__ import annotations

import datetime
import os
import sys
import threading
import time
import traceback

_T0 = time.perf_counter()
_WALL0 = time.time()
_marks: list[tuple[str, float]] = []
_proc_start_offset: float | None = None   # 进程创建 → 本模块导入，秒


def _process_age() -> float | None:
    """进程已运行秒数（拿不到返回 None）。"""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.windll.kernel32
            h = k32.GetCurrentProcess()
            c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
            if not k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                return None
            ft = (c.dwHighDateTime << 32) | c.dwLowDateTime     # 100ns since 1601
            created = ft / 1e7 - 11644473600.0
            return max(0.0, time.time() - created)
        with open(f"/proc/{os.getpid()}/stat") as f:
            st = int(f.read().rsplit(")", 1)[1].split()[19])
        with open("/proc/uptime") as f:
            up = float(f.read().split()[0])
        return max(0.0, up - st / os.sysconf("SC_CLK_TCK"))
    except Exception:
        return None


_age = _process_age()
if _age is not None:
    _proc_start_offset = max(0.0, _age - (time.perf_counter() - _T0))


def elapsed() -> float:
    """距进程创建（拿不到则距本模块导入）的秒数。"""
    return (time.perf_counter() - _T0) + (_proc_start_offset or 0.0)


def mark(name: str) -> None:
    _marks.append((name, elapsed()))


def _path():
    try:
        from .crash import log_dir
        return log_dir() / "startup.log"
    except Exception:
        return None


def _write(text: str) -> None:
    p = _path()
    if p is None:
        return
    try:
        # 只保留最近约 200KB，避免无限增长
        if p.exists() and p.stat().st_size > 200_000:
            data = p.read_text(encoding="utf-8", errors="ignore")[-100_000:]
            p.write_text(data, encoding="utf-8")
        with open(p, "a", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


def flush_marks() -> None:
    try:
        from . import __version__
    except Exception:
        __version__ = "?"
    lines = [f"\n===== {datetime.datetime.fromtimestamp(_WALL0):%Y-%m-%d %H:%M:%S} 启动 "
             f"v{__version__} frozen={getattr(sys, 'frozen', False)} Python {sys.version.split()[0]} ====="]
    if _proc_start_offset is not None:
        lines.append(f"  {_proc_start_offset:7.3f}s  进程创建 → Python 开始执行（exe 引导/解释器初始化）")
    prev = 0.0
    for name, t in _marks:
        lines.append(f"  {t:7.3f}s  (+{t - prev:6.3f})  {name}")
        prev = t
    _write("\n".join(lines) + "\n")
    _marks.clear()


class StallWatchdog:
    """主线程卡顿看门狗：Qt 定时器每 50ms 打点；后台线程发现超过 threshold 未打点，就抓主线程调用栈。"""

    def __init__(self, duration: float = 40.0, threshold: float = float(os.environ.get("CT_STALL_MS", "250")) / 1000):
        self.duration = duration
        self.threshold = threshold
        self._beat = time.perf_counter()
        self._main_id = threading.main_thread().ident
        self._stop = False
        self._timer = None
        self._reports: list[str] = []
        self._max_stack_dumps = 12
        self._started = time.perf_counter()

    def start(self):
        from PySide6.QtCore import QTimer
        self._timer = QTimer()
        self._timer.timeout.connect(self._tick)
        self._timer.start(50)
        threading.Thread(target=self._run, name="stall-watchdog", daemon=True).start()
        QTimer.singleShot(int(self.duration * 1000), self.stop)

    def _tick(self):
        self._beat = time.perf_counter()

    def stop(self):
        if self._stop:
            return
        self._stop = True
        if self._timer is not None:
            self._timer.stop()
        if self._reports:
            _write("  -- 主线程卡顿 --\n" + "".join(self._reports))
        else:
            _write(f"  -- 窗口显示后 {time.perf_counter() - self._started:.0f}s 内无超过 {self.threshold * 1000:.0f}ms 的主线程卡顿 --\n")

    def _run(self):
        end = time.perf_counter() + self.duration + 1
        while not self._stop and time.perf_counter() < end:
            time.sleep(self.threshold / 2)
            gap = time.perf_counter() - self._beat
            if gap < self.threshold:
                continue
            frame = sys._current_frames().get(self._main_id)
            stack = "".join(traceback.format_stack(frame, limit=25)) if frame is not None else ""
            began = self._beat
            # 等它恢复，记录总时长
            while not self._stop and self._beat == began and time.perf_counter() < end:
                time.sleep(0.02)
            total = time.perf_counter() - began
            t = (began - _T0) + (_proc_start_offset or 0.0)
            head = f"  {t:7.3f}s  卡住 {total * 1000:.0f}ms\n"
            if len(self._reports) < self._max_stack_dumps:
                self._reports.append(head + "".join("      " + ln + "\n" for ln in stack.rstrip().splitlines()[-30:]))
            else:
                self._reports.append(head)
