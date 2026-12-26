"""MuMu 12 Windows adapter. Never send commands to an implicit/default device."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

PACKAGE = "com.bilibili.azurlane"
REMOTE = f"/sdcard/Android/data/{PACKAGE}/files"
META = re.compile(r"(?:hashes(?:-[\w-]+)?\.csv|version(?:-[\w-]+)?\.txt)")


def discover():
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for prefix in ("SOFTWARE", r"SOFTWARE\WOW6432Node"):
            try:
                key = winreg.OpenKey(hive, prefix + r"\Microsoft\Windows\CurrentVersion\Uninstall")
            except OSError:
                continue
            with key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as item:
                            if "mumu" not in winreg.QueryValueEx(item, "DisplayName")[0].lower():
                                continue
                            path = Path(winreg.QueryValueEx(item, "InstallLocation")[0]) / "nx_main"
                            if path.is_absolute() and (path / "MuMuManager.exe").is_file():
                                return str(path)
                    except OSError:
                        continue
    return ""


def external_process(args):
    # MuMu ships its own Qt. Neither PySide's plugins nor the frozen app's
    # DLL directory may be inherited by MuMuManager.
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("QT_", "QML_", "QML2_", "PYSIDE_", "_PYI_"))}
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                      if not p.casefold().startswith(bundled.casefold()))
    if bundled and os.name == "nt":
        import ctypes
        set_dir = ctypes.windll.kernel32.SetDllDirectoryW
        set_dir(None)
    try:
        return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                cwd=Path(args[0]).parent,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        if bundled and os.name == "nt":
            set_dir(bundled)


def command(args, stopped=lambda: False, timeout=30):
    end = time.monotonic() + timeout
    with external_process(args) as proc:
        while True:
            try:
                out, err = proc.communicate(timeout=.25)
                break
            except subprocess.TimeoutExpired:
                if stopped() or time.monotonic() > end:
                    proc.kill()
                    proc.communicate()
                    raise RuntimeError("已取消" if stopped() else "MuMu 响应超时，请检查模拟器后重试")
        if proc.returncode:
            raise RuntimeError((err or out).decode("utf8", "replace")[-350:] or "MuMu 命令失败")
        return out.decode("utf8", "replace").strip()


class Manager:
    def __init__(self, folder):
        path = Path(folder)
        if (path / "nx_main").is_dir():
            path /= "nx_main"
        self.exe = path / "MuMuManager.exe"
        self.adb = path / "adb.exe"
        if not path.is_absolute() or not self.exe.is_file() or not self.adb.is_file():
            raise ValueError("请选择含 MuMuManager.exe 和 adb.exe 的 MuMu 安装目录或 nx_main")

    def instances(self):
        info = json.loads(command([self.exe, "info", "-v", "all"]))
        return [row for row in info.values() if isinstance(row, dict) and "index" in row]

    def launch(self, index):
        command([self.exe, "control", "-v", str(int(index)), "launch"])

    def connect(self, index, stopped=lambda: False):
        row = next((r for r in self.instances() if str(r["index"]) == str(index)), {})
        if not row.get("is_android_started") or not row.get("adb_port"):
            raise RuntimeError("请先启动所选 MuMu 实例并等待 Android 就绪，确认已启用本地 ADB")
        serial = f"127.0.0.1:{int(row['adb_port'])}"
        command([self.adb, "connect", serial], stopped)
        device = Device([self.adb, "-s", serial], stopped)
        if not device.shell("pm path " + PACKAGE).startswith("package:"):
            raise RuntimeError("当前实例未安装碧蓝航线国服，请切换实例")
        return device


class Device:
    def __init__(self, adb, stopped):
        self.adb, self.stopped = adb, stopped

    def shell(self, text, timeout=30):
        return command([*self.adb, "shell", text], self.stopped, timeout)

    def pull(self, source, target):
        command([*self.adb, "pull", source, Path(target).resolve()], self.stopped, 900)

    def pull_many(self, sources, folder):
        command([*self.adb, "pull", *sources, Path(folder).resolve()], self.stopped, 900)

    def metadata(self):
        from tempfile import TemporaryDirectory
        names = self.shell(f"cd {REMOTE} && ls hashes*.csv version*.txt").splitlines()
        if "hashes.csv" not in names or not all(META.fullmatch(n) for n in names):
            raise ValueError("游戏资源清单不完整，请先在游戏中下载资源")
        with TemporaryDirectory() as tmp:
            command([*self.adb, "pull", *(REMOTE + "/" + n for n in names), tmp], self.stopped, 90)
            return {n: (Path(tmp) / n).read_bytes() for n in names}

    def apk(self):
        path = next((line[8:] for line in self.shell("pm path " + PACKAGE).splitlines()
                     if re.fullmatch(r"package:/data/app/[a-zA-Z0-9_~+=./-]+/base\.apk", line)), None)
        if not path:
            raise ValueError("无法确定 base.apk 位置")
        size = int(self.shell("stat -c %s " + path))
        digest = self.shell("sha256sum " + path, 240).split()[0]
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("无法校验原始 APK")
        return path, size, digest
