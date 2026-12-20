# SPDX-License-Identifier: MPL-2.0
"""The desktop, inspector and dialogs share one application palette."""

from string import Template

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

from .components import DATA

CHOICES = (
    ("light", "浅色", "sun"),
    ("dark", "深色", "moon"),
    ("system", "跟随系统", "screen"),
)
LIGHT = dict(
    canvas="#F1F5FC",
    panel="#FFFFFF",
    field="#F7F9FD",
    border="#D4DEED",
    line="#DFE6F2",
    ink="#142342",
    sub="#405373",
    muted="#546986",
    pale="#EBF1FB",
    hover="#E3EDFF",
    select="#E7F1FF",
    blue="#0867F6",
    accent="#095FE7",
    ring="#649BFF",
    track="#D6DEED",
    idle="#90A3BF",
    warning="#AD4C13",
    danger="#B23441",
    redbg="#FFF0F0",
    inactive="#87AEF6",
    ghost="#4E76BA",
    edge="#B3CCFA",
    tab="#FFFFFF",
    active="#0A5BF0",
)
DARK = dict(
    canvas="#0A1424",
    panel="#122238",
    field="#1A304B",
    border="#354E6D",
    line="#293F5B",
    ink="#F0F5FF",
    sub="#D4E2F8",
    muted="#9EB5D3",
    pale="#1B324E",
    hover="#214269",
    select="#183A62",
    blue="#1072FA",
    accent="#65B2FF",
    ring="#439CFF",
    track="#395574",
    idle="#607E9F",
    warning="#FFC08C",
    danger="#FFBCAD",
    redbg="#402932",
    inactive="#2458A2",
    ghost="#83B4EA",
    edge="#3B6898",
    tab="#0867F6",
    active="#FFFFFF",
)


def preferences():
    return QSettings(str(DATA / "appearance.ini"), QSettings.IniFormat)


def preferred():
    key = preferences().value("theme", "system")
    return key if key in {choice[0] for choice in CHOICES} else "system"


def resolve(preference, scheme=None):
    if preference in ("light", "dark"):
        return preference
    if scheme is None:
        scheme = QApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Unknown:
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                return (
                    "light"
                    if winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
                    else "dark"
                )
        except (ImportError, OSError):
            pass
    return "dark" if scheme == Qt.ColorScheme.Dark else "light"


def colors(widget):
    while widget and widget.property("night") is None:
        widget = widget.parentWidget()
    return DARK if widget and widget.property("night") else LIGHT


def stylesheet(dark):
    return _STYLE.substitute(DARK if dark else LIGHT)


_STYLE = Template("""
QWidget {color:$ink;font-family:"Microsoft YaHei UI","Microsoft YaHei";font-size:14px;}
QMainWindow,QWidget#base{background:$canvas;}
QFrame#player,QFrame#right{background:$panel;border:1px solid $line;border-radius:14px;}
QFrame#title{background:$panel;border:0;border-bottom:1px solid $line;}
QFrame#tabs,QFrame#device{background:$pale;border:1px solid $line;border-radius:13px;}
QFrame#hr{background:$line;border:0;min-height:1px;max-height:1px;}
QLabel{background:transparent;}
QLabel#brand{font-size:21px;font-weight:700;}
QLabel#headline{font-size:18px;font-weight:700;}
QLabel#section{font-size:14px;color:$ink;}
QLabel#medium{font-size:15px;font-weight:600;}
QLabel#muted{font-size:14px;color:$sub;}
QLabel#badge{font-size:13px;color:$ink;font-weight:500;}
QLabel#timer{font:14px "Consolas";color:$sub;}
QLabel#time{font-size:14px;color:$accent;font-weight:600;}
QLabel#hint,QLabel#cacheCount{font-size:12px;color:$muted;}
QLabel#value{color:$ink;background:$field;border:1px solid $border;border-radius:8px;padding:0 12px;min-height:36px;}
QLabel#cacheTotal{font-size:25px;color:$accent;font-weight:650;}
QLabel#ready{color:$accent;font-weight:600;}
QLabel#warning{color:$warning;}
QDialog,QMessageBox,QMenu{background:$panel;}
QFrame#engineBox,QFrame#cachePanel{background:$field;border:1px solid $line;border-radius:12px;}
QTreeWidget,QTextEdit{background:$field;border:1px solid $border;color:$ink;selection-background-color:$select;selection-color:$ink;}
QHeaderView::section{background:$pale;color:$sub;border:0;padding:6px;}
QToolTip{background:$panel;color:$ink;border:1px solid $border;padding:6px;}
QMessageBox QLabel{min-width:140px;}
QScrollArea,QScrollArea>QWidget,QScrollArea>QWidget>QWidget {background:transparent;}
QScrollBar:vertical{background:transparent;width:6px;margin:0;}
QScrollBar::handle:vertical{background:$track;border-radius:3px;min-height:25px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QComboBox{background:$field;border:1px solid $border;border-radius:8px;padding:5px 11px;min-height:25px;}
QComboBox:hover,QComboBox:focus{border-color:$ring;}
QComboBox::drop-down{border:0;width:24px;}
QComboBox::down-arrow{width:0;height:0;image:none;}
QComboBox QAbstractItemView{background:$panel;color:$ink;border:1px solid $border;selection-background-color:$select;selection-color:$accent;outline:none;}
QComboBox QAbstractItemView::item{padding:6px;min-height:25px;}
QCheckBox{spacing:9px;font-weight:550;}
QCheckBox:disabled,QComboBox:disabled{color:$muted;}
QCheckBox#cacheChoice::indicator{width:16px;height:16px;background:transparent;border:none;}
QPushButton{background:$field;border:1px solid $border;border-radius:8px;min-height:35px;padding:0 11px;font-weight:500;}
QPushButton:hover{background:$hover;border-color:$ring;}
QPushButton:pressed{background:$select;}
QPushButton:focus{border-color:$ring;}
QPushButton:disabled{color:$muted;background:$pale;border-color:$line;}
QPushButton#ghost,QPushButton#caption,QPushButton#close,QPushButton#theme,QPushButton#experiment{
    background:transparent;border:1px solid transparent;min-height:29px;padding:0 5px;color:$ink;font-size:13px;}
QPushButton#ghost:disabled{color:$idle;}
QPushButton#ghost:hover,QPushButton#caption:hover,QPushButton#experiment:hover,QPushButton#theme:hover{background:$hover;}
QPushButton#close:hover{background:#D63945;color:white;}
QPushButton#ghost:focus,QPushButton#experiment:focus,QPushButton#theme:focus{border-color:$ring;}
QPushButton#theme{border-radius:12px;padding:0 9px;font-weight:550;}
QPushButton#theme:checked{background:$tab;color:$active;border-color:$edge;font-weight:650;}
QPushButton#nav{text-align:left;}
QPushButton#nav:checked,QPushButton#ghost:checked{background:$select;border:1px solid $ring;color:$accent;}
QPushButton#mode{min-height:72px;max-height:72px;padding:0;border:none;}
QPushButton#toggle{min-height:36px;max-height:36px;padding:0;border:none;}
QPushButton#folder{font-size:14px;text-align:left;padding:0 9px;}
QPushButton#preview{background:$panel;border:1px solid $blue;color:$accent;font-size:16px;font-weight:600;min-height:40px;}
QPushButton#preview:hover{background:$select;}
QPushButton#preview:disabled{background:$field;border-color:$edge;color:$ghost;}
QPushButton#main{background:$blue;color:white;border:0;font-size:16px;font-weight:650;min-height:40px;}
QPushButton#main:hover{background:#005BE8;}
QPushButton#main:pressed{background:#094BBE;}
QPushButton#main:disabled{background:$inactive;color:#FFFFFF;}
QPushButton#main[exportButton="true"]{min-height:47px;}
QPushButton#preview{min-height:44px;}
QPushButton#main:focus{border:2px solid $ring;}
QPushButton#cancel{color:$danger;background:$redbg;border:1px solid $danger;}
QProgressBar{background:$track;border:0;border-radius:3px;max-height:6px;}
QProgressBar::chunk{background:$blue;border-radius:3px;}
QSlider::groove:horizontal{height:6px;background:$track;border-radius:3px;}
QSlider::sub-page:horizontal{background:$blue;border-radius:3px;}
QSlider::handle:horizontal{background:#FFFFFF;border:1px solid $blue;width:16px;margin:-6px 0;border-radius:9px;}
QSlider::handle:horizontal:hover{border:2px solid $ring;}
QSlider#timeline::handle:horizontal{background:$blue;width:12px;margin:-4px 0;border-radius:7px;}
QSlider::sub-page:horizontal:disabled{background:$track;}
""")
