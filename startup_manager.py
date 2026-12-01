"""
Windows Auto-Startup Manager for NALA.
Handles automatic startup on system boot.
"""
import os
import sys
import winreg
from pathlib import Path


def _startup_names():
    return ("NALA",)


def get_startup_path():
    """Get the path to the startup scripts."""
    if getattr(sys, "frozen", False):
        return sys.executable
    return Path(__file__).resolve().parent / "main.py"


def get_startup_command():
    """Get the command to run at startup."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{Path(__file__).resolve().parent / "main.py"}"'


def enable_auto_startup():
    """Enable auto-startup for NALA in the Windows Registry."""
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        reg_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE)

        for value_name in _startup_names():
            try:
                winreg.DeleteValue(reg_key, value_name)
            except FileNotFoundError:
                pass

        command = get_startup_command()
        winreg.SetValueEx(reg_key, "NALA", 0, winreg.REG_SZ, command)
        winreg.CloseKey(reg_key)

        print("[STARTUP] ✅ Auto-startup enabled")
        return True
    except Exception as e:
        print(f"[STARTUP] ❌ Failed to enable auto-startup: {e}")
        return False


def disable_auto_startup():
    """Disable auto-startup for NALA from the Windows Registry."""
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        reg_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE)

        for value_name in _startup_names():
            try:
                winreg.DeleteValue(reg_key, value_name)
            except FileNotFoundError:
                pass

        print("[STARTUP] ✅ Auto-startup disabled")
        winreg.CloseKey(reg_key)
        return True
    except Exception as e:
        print(f"[STARTUP] ❌ Failed to disable auto-startup: {e}")
        return False


def is_auto_startup_enabled():
    """Check if auto-startup is enabled."""
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        reg_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ)

        for value_name in _startup_names():
            try:
                value, _ = winreg.QueryValueEx(reg_key, value_name)
                winreg.CloseKey(reg_key)
                return True if value else False
            except FileNotFoundError:
                continue
        winreg.CloseKey(reg_key)
        return False
    except Exception as e:
        print(f"[STARTUP] ❌ Error checking auto-startup: {e}")
        return False
