# SPDX-License-Identifier: MPL-2.0
"""Local, unattended packaged check. It uses only a built-in synthetic source."""

import json
import subprocess
import tempfile
import traceback
from pathlib import Path
from dataclasses import replace
from time import monotonic, sleep

from PySide6.QtCore import Qt

from .engine import FF, NO_WINDOW, probe
from .brand import VERSION
from .components import RES, configure, verify
from .window import Window
from .cache_dialog import CacheDialog


def run(app, quick=False, args=()):
    import os
    import uuid
    job_id = uuid.uuid4().hex
    if len(args) > 1:
        return 2
    log = Path(args[0]) if args else Path(tempfile.gettempdir()) / f"OJingBo-{job_id}.json"
    if log.suffix.lower() != ".json" or log.exists():
        return 2
    report = {"checks": [], "ok": False, "version": VERSION, "id": job_id,
              "mode": "quick" if quick else "full"}
    win = None

    def check(cond, description):
        if not cond:
            raise RuntimeError(description)
        report["checks"].append(description)

    def wait(ok, seconds=60):
        until = monotonic() + seconds
        while not ok():
            app.processEvents()
            if report.get("dialog"):
                raise RuntimeError(str(report["dialog"]))
            if monotonic() > until:
                raise TimeoutError(win.status.text())
            sleep(0.012)
        app.processEvents()

    try:
        verify(RES, "core")
        report["vsr_setup"] = configure() if quick else None
        with tempfile.TemporaryDirectory(prefix="OJDiag-") as folder:
            dest = Path(folder)
            source = dest / "离线 样片.mp4"
            result = subprocess.run(
                [
                    FF,
                    "-nostdin",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=size=1920x1080:rate=30:duration=1.2",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    source,
                ],
                check=False,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=20,
                creationflags=NO_WINDOW,
            )
            check(result.returncode == 0, "本地测试图生成")
            win = Window()
            win.setAttribute(Qt.WA_DontShowOnScreen)
            win.dialog = lambda *a, **kw: report.update(dialog=[*a, kw])
            report["engines"] = []
            win.renderer.completed.connect(
                lambda *_: report["engines"].append(
                    {"actual": win.renderer.engine, "fallback": win.renderer.fallback}
                )
            )
            win.show()
            try:
                wait(lambda: win.powered)
                report["gpu"] = win.gpu.text()
                initial_theme = win.theme_mode
                try:
                    for mode in ("light", "dark"):
                        win.theme_mode = mode
                        win.apply_theme()
                        check(
                            win.current_theme == mode and win.theme_buttons[mode].isChecked()
                            and not win.view.bg.isNull() and win.view.empty,
                            ("浅色" if mode=="light" else "深色") + "鲸鱼背景与主题按钮",
                        )
                    win.theme_mode = "system"
                    win.system_theme_changed(Qt.ColorScheme.Dark)
                    dark = win.current_theme == "dark"
                    win.system_theme_changed(Qt.ColorScheme.Light)
                    check(dark and win.current_theme=="light", "响应系统主题切换信号")
                finally:
                    win.theme_mode = initial_theme
                    win.apply_theme()
                from .neural import gpu_issue
                report["third_party"] = {"device":gpu_issue(win.gpu_names) or "RTX 50 候选",
                                         "tested":False, "enabled":bool(win.neural)}
                check(win.neural is None and win.effects.isHidden(), "实验引擎默认关闭")
                sizes = {s.width() for s in win.windowIcon().availableSizes()}
                check({16, 24, 32, 48, 256} <= sizes and not app.windowIcon().isNull(), "蓝鲸播放图标与多尺寸资源")
                check(win.enhance.isChecked(), "AI 画质增强默认开启")
                win.open_file(source)
                wait(lambda: win.media and not win.view.img.isNull())
                check(not win.view.empty and win.view.importer.isHidden(), "播放时隐藏主题插画")
                check(win.media.frames == 36, "中文路径、无声视频、读取首帧")
                win.export.click()
                check(not win.settings.isEnabled(), "渲染时禁用缓存管理")
                wait(lambda: win.last_output is not None)
                out = probe(win.last_output)
                check(
                    out.frames == 36 and out.width == 1920 and not out.audio,
                    "直接导出原始尺寸",
                )
                modes = [(win.hd, "原始尺寸"), (win.uhd, "4K")]
                for button, name in (modes[:1] if quick else modes):
                    button.click()
                    win.preview.click()
                    wait(
                        lambda: (
                            win.preview_start is not None
                            and not win.view.img.isNull()
                            and not win.renderer.job
                        )
                    )
                    check(
                        win.view.compare
                        and win.view.img.width()
                        == (3840 if button is win.uhd else 1920)
                        and win.view.raw.width() == 1920,
                        name + " 同步预览",
                    )
                report["encoder"] = "NVENC" if win.nvenc else "CPU"
                if not quick:
                    win.player.pause()
                    win.pixel.click()
                    win.pair.request(15)
                    wait(lambda: win.displayed == 15)
                    win.step(1)
                    wait(lambda: win.displayed == 16)
                    win.step(-1)
                    wait(lambda: win.displayed == 15)
                    check(win.view.native and win.displayed == 15, "原生像素定位和前后逐帧")
                    win.fit.click()
                    cache_view = CacheDialog(win)
                    cache_view.setAttribute(Qt.WA_DontShowOnScreen)
                    cache_view.show()
                    wait(lambda: cache_view.worker is None)
                    preview_paths = {
                        entry.path for entry in cache_view.items if entry.group == "preview"
                    }
                    check(
                        preview_paths == {win.raw_preview, win.temp_preview}
                        and not cache_view.boxes["preview"].isChecked(),
                        "缓存管理识别两路预览并默认保留",
                    )
                    cache_view.close()
                    cache_view.deleteLater()
                    win.export.click()
                    wait(lambda: win.renderer.job is None)
                    out = probe(win.last_output)
                    check(
                        out.frames == 36 and out.width == 3840 and out.height == 2160,
                        "预览后导出 4K",
                    )
                    win.enhance.click()
                    check(
                        win.preview_start is None and not win.temp_preview,
                        "关闭增强使旧预览失效",
                    )
                    win.hd.click()
                    win.export.click()
                    wait(lambda: not win.renderer.job)
                    check(
                        win.renderer.engine == "Anime4K"
                        and not win.renderer.fallback
                        and probe(win.last_output).frames == 36,
                        "手动选择 Anime4K",
                    )
                    win.creative.look = replace(win.creative.look, depth=42, bloom=12)
                    win.export.click()
                    wait(lambda: not win.renderer.job, 100)
                    report["depth"] = win.renderer.depth_provider
                    check(
                        bool(report["depth"]) and probe(win.last_output).frames == 36,
                        "AI 景深与柔光合成",
                    )
                    check(not list(dest.glob(".ojb-*.partial.*")), "清理临时文件")
                report["ok"] = True
            finally:
                win.close()
                wait(lambda: not win.isVisible(), 10)
    except Exception:  # noqa: BLE001 - preserve full diagnostics in a windowless build
        report["error"] = traceback.format_exc()
        report["ok"] = False
    try:
        with log.open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        if os.environ.get("OJINGBO_REPORT_COPY"):
            target = Path(os.environ["OJINGBO_REPORT_COPY"])
            if target.suffix.lower() == ".json" and not target.exists():
                with target.open("x", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=2)
    except OSError:
        return 2
    return 0 if report["ok"] else 1
