"""Windows 开机自启(HKCU Run)的注册与注销,供 `autostart` 子命令使用。

与 aqt/autostart.py 同一思路(参考 quire 的 autostart 自修复):这里只管
lan_sync serve 守护进程的独立条目,Anki GUI 的条目归 aqt 管。
"""

from __future__ import annotations

import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AnkiLanSync"


def update(command: str | None) -> None:
    """写入/修复/删除 Run 条目;[command] 为 None 时删除。

    注册表不可用时静默失败——自启动失败不能挡住同步本身。
    """
    if sys.platform != "win32":
        return

    import winreg

    try:
        with winreg.OpenKeyEx(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE,
        ) as key:
            try:
                current, _type = winreg.QueryValueEx(key, VALUE_NAME)
            except OSError:
                current = None
            if command is None:
                if current is not None:
                    winreg.DeleteValue(key, VALUE_NAME)
            elif current != command:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
    except OSError:
        pass


def is_registered() -> bool:
    if sys.platform != "win32":
        return False

    import winreg

    try:
        with winreg.OpenKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE
        ) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except OSError:
        return False
