import argparse
import sys
from pathlib import Path

from painting_restore.rendering import VERSION, restore_unpacked
from painting_restore.tasks import Job, choose, execute, locate

def main():
    # Windows GUI builds have no console. Keep redirected CLI output portable.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="碧蓝航线 静态立绘还原工具")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {VERSION}")
    ap.add_argument("--bundles", help="AssetBundles 根目录(含 painting/)")
    ap.add_argument("--out", help="输出目录")
    ap.add_argument("--only", help="只处理这些立绘名, 逗号分隔")
    ap.add_argument("--layer", action="store_true", help="同时导出各图层")
    ap.add_argument("--no-face", action="store_true", help="不导出表情差分")
    ap.add_argument("--no-face-align", action="store_true",
                    help="关闭表情贴图自动对齐(默认开启)")
    ap.add_argument("--jobs", type=int, help="最多处理 N 个(调试用)")
    ap.add_argument("--unpacked", nargs=3, metavar=("TEXDIR", "MESHDIR", "OUTDIR"),
                    help="仅用解包好的 Texture2D/Mesh 目录做分层还原")
    ap.add_argument("--gui", action="store_true", help="打开图形界面")
    ap.add_argument("--asset-type",choices=("painting","spine","live2d","background","startup"),default="painting",help="立绘、动态素材、过场背景或启动图导出")
    ap.add_argument("--mode", choices=("all", "changed", "new", "missing"), default="all",
                    help="导出模式：全部、增量、从未导出、补齐缺失或失败")
    ap.add_argument("--mumu-list", action="store_true", help="列出 MuMu 实例")
    ap.add_argument("--mumu-check", type=int, metavar="INDEX", help="只读检测所选实例更新，需指定 --bundles")
    ap.add_argument("--mumu-dir", help="MuMu 安装目录或 nx_main 目录")
    a = ap.parse_args()

    if a.mumu_list or a.mumu_check is not None:
        from painting_restore.sync.mumu import Manager, discover
        from painting_restore.sync.transfer import plan, package_path
        try:
            manager = Manager(a.mumu_dir or discover())
            if a.mumu_list:
                for row in manager.instances():
                    print(row["index"], row.get("name", ""), "运行中" if row.get("is_android_started") else "未启动")
                return 0
            result = plan(manager.connect(a.mumu_check), package_path(a.bundles or ""))
            print(result.summary())
            for name, (reason, size, _) in result.changes.items():
                print(reason, size, name)
            for name in result.removed:
                print("保留", name)
            return 0
        except (OSError, RuntimeError, ValueError) as error:
            ap.error(str(error))

    if a.gui or len(sys.argv) == 1:
        from painting_restore.desktop import gui
        return gui()
    if a.unpacked:
        restore_unpacked(*a.unpacked, only=a.only)
        return
    if a.bundles:
        only = [s.strip() for s in a.only.split(",")] if a.only else None
        try:
            root = locate(a.bundles)
            names = choose(root, only, a.jobs, a.asset_type)
        except ValueError as exc:
            ap.error(str(exc))
        job = Job(root, Path(a.out or root.parent / "还原输出"), names,
                  expressions=not a.no_face, layers=a.layer, align=not a.no_face_align,
                  asset_kind=a.asset_type, mode=a.mode)
        def report(event):
            if event.kind == "result":
                print(f"[{event.done}/{len(names)}] {event.result}", flush=True)
        return int(any(r.status not in {"成功", "已导出（有说明）", "已跳过"} for r in execute(job, report)))
    ap.print_help()


if __name__ == "__main__":
    sys.exit(main())
