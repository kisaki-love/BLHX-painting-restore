# 碧蓝航线资源工作台 · v2.0.1

在**画廊**里挑选角色，切换到**工作台**检查图层和表情，再将当前画面另存为透明 PNG。也可以批量导出本地《碧蓝航线》的静态立绘、Spine、Live2D、剧情背景和登录图。

**[下载 v2.0.1 Windows x64 便携包](https://github.com/kisaki-love/BLHX-painting-restore/releases/download/v2.0.1/PaintingRestore-v2.0.1-windows-x64.zip)** · [本版更新](https://github.com/kisaki-love/BLHX-painting-restore/releases/tag/v2.0.1) · [所有发布](https://github.com/kisaki-love/BLHX-painting-restore/releases) · [English](#english)

**仅供个人非商业学习与交流。** 请使用有权处理的本地文件，未经许可不得商用。工具不附带游戏资源。

**v2.0.1 更新**　Live2D 导出队列现在会提示未匹配的动画绑定，并标明是否涉及默认待机。点击「需关注」查看说明，详情见 [更新记录](CHANGELOG.md)。

## 画廊 · 先预览，再选择

单击卡片查看高清静态立绘，点击角标勾选多个角色。切换到工作台后，搜索词、当前角色和勾选项都会保留。

![v2.0.0 画廊：资源卡片、批量勾选与高清预览](docs/v2-0-0-gallery.png)

## 工作台 · 检查图层，另存当前画面

打开右侧「图层」，单击切换显隐，按住 Ctrl 单击可单独查看一层。使用「导出当前画面」保存当前组合，使用「导出所选」按常规规则批量导出。

![v2.0.0 工作台：紧凑列表、透明画布和图层面板](docs/v2-0-0-workbench.png)

> 两张截图均来自 v2.0.0 桌面程序。帆船是专为界面演示绘制的示例素材，实际图层和表情取决于本地资源。软件不附带游戏文件，无需模拟器即可使用本地功能。

**从旧版升级**　请解压到新目录。版本号变化可能触发增量重导，建议先勾选少量资源试用，并备份手工修改过的成品。

## 三步开始

1. **解压**整份 ZIP，双击 `PaintingRestore.exe`。保留同目录的 `_internal` 文件夹。
2. **导入**本地游戏包根目录、`files` 或 `AssetBundles`。可拖入文件夹，也可粘贴路径后按 Enter。左侧的 **目录指南** 有路径示例。
3. **在左侧选资源类型**，中间搜索并勾选，底部设定输出目录并开始导出。队列里可打开实际产物、取消本批或重试未完成的资源。

## 预览操作与设置

- 选中资源后可按空格切换勾选状态。左侧「资源目录」可重新显示路径栏。
- 静态立绘先展示缩略图，再按需还原完整画面。滚轮缩放、按住左键拖动，双击进入全屏，Esc 返回。1:1 按物理像素显示。Spine 与 Live2D 展示游戏缩略图，不播放动画。
- 在「图层」面板切换表情。再次 Ctrl + 单击同一层可恢复全部图层。已画进同一贴图的内容无法单独拆分。点击「恢复默认」还原原始图层与默认表情。
- 「导出当前画面」按原始分辨率另存透明 PNG，保留可见图层和表情，不包含界面底色、缩放和拖动。请选择新文件名。原有普通导出、增量导出与另存互相独立。
- 右上角设置可更改显示、目录和同步偏好，保存后生效。默认跟随系统缩放，窗口空间不足时可滚动查看。面板使用雾白渐变，透明效果取决于系统设置及 Windows 支持情况。

## 本地更新检测（无需 MuMu）

1. 手动替换资源前，点击顶部「本地更新」，选择游戏包、files 或 AssetBundles 目录，点击「检测更新」和「保存当前快照」。
2. 从手机、其他模拟器或备份更新文件后，在相同位置再次检测。可按资源名称或路径过滤新增、修改和移除的条目。查看结果不会自动覆盖基准。
3. 确认后再保存快照，作为下一次比较的起点。若要导出，请回到工作台重新「识别」，再使用「增量导出」。本地快照和导出记录互相独立。

快照按资源路径分别保存在 %LOCALAPPDATA% 下的 PaintingRestore/snapshots。散装文件按大小、修改时间和创建时间比较，复制时改变时间可能被列为修改，保留全部时间且大小相同的替换可能漏报。APK 内置资源比较大小和 CRC，已下载的同名资源优先。检测不依赖游戏清单，不修改或删除游戏文件。

## 从 MuMu 同步和检测更新

1. 在 Windows 上打开 MuMu 的 Android 12 实例，确认国服游戏已完成更新。使用模拟器自带的本地 ADB，无需 Root。工具只读取游戏清单、所需资源及可选 APK，不会操作游戏。
2. 点击「MuMu 同步」。若未识别到安装位置，选择含 nx_main 的 MuMu 安装目录。可从下拉框选实例，启动后等待 Android 就绪并刷新。
3. 选择本机游戏包目录（files 的上一级）。默认勾选「完整 AssetBundles」「同步原始 APK」和「同步后提示增量导出」，默认关闭逐文件校验。只需要工具相关资源时可取消「完整 AssetBundles」。
4. 点击「检测更新」，可输入资源名过滤明细。搜索只过滤显示，不改变同步范围。版本和新增、更新、修复、保留数量按文件统计。首次检测对照本机已有清单，之后使用上一次同步快照；没有本地基线时无法区分历史更新和初次下载。保留项只表示新清单不再列出，工具不删除本机旧文件。
5. 点击「同步并识别」并核对目标。已有的差异文件会被替换。先暂停其他程序对该目录的读写。工具先下载到 .painting-restore，校验后再次读取模拟器清单，最后逐文件替换，整批替换期间请勿关机。中断后重新检测并同步即可复用已校验文件。最近 20 次同步记录可在窗口下方查看。
6. 快速检测依赖清单和文件大小，无法发现清单未变且大小相同的本地损坏。怀疑损坏时勾选「逐文件校验」。同步不会复制账号、私人缓存与崩溃日志。原始 APK 和缓存只在本机使用，不要加入版本库。

## 增量导出

在当前分类勾选条目后点击「增量导出」，未勾选时范围为该分类全部条目。同步窗口也可勾选「同步后提示增量导出」。首次使用没有成功记录，可能导出大量文件，建议先选少量条目试用。

- **新增、变化及缺失** 会补齐未导出、上次失败或成品缺失的条目，并重新处理资源依赖、版本或选项有变化的条目。
- **仅从未导出** 只处理当前来源、输出目录和分类下没有记录的条目。
- **补齐缺失或失败** 处理没有记录、上次失败，或成品被删除或改动的条目。若希望保留手工修改，请先备份或使用新目录。
- 普通「导出所选」仍会强制导出。静态文件会按原规则替换，动态模型继续保留旧目录。仅执行素材检查不会标记为已导出。

记录存放在本机 %LOCALAPPDATA% 下的 PaintingRestore/exports.sqlite。增量判断使用文件大小、时间和文件标识等信息，替换 APK 后引用其中资源的条目可能重新导出。清理记录后首次导出将重新建立基线。

命令行可使用 --mumu-list 列举实例，--mumu-check 0 --bundles "游戏包目录" 只读检测工具资源。导出时使用 --mode changed、--mode new 或 --mode missing；默认 all。

## 可以导出什么

| 资源 | 输出 |
| --- | --- |
| **静态立绘** | 透明 PNG 主图、表情差分、可选分层 PNG，另有素材检查入口。 |
| **Spine 动态立绘** | 骨骼、图集和贴图。多层模型的顺序、变换与初始动作记录在 `parts.json`。 |
| **Live2D 模型** | `.model3.json`、`.moc3`、贴图、原始 Unity 动作和转换后的 Cubism 动作。 |
| **过场与剧情** | 剧情场景、剧情地图底图、画廊原图、可作为加载图的一格漫画及加载贴图。 |
| **启动与登录** | 静态登录背景、游戏标志及包体内可用的更新背景。 |

搜索和勾选按资源类型保留。资源列表按原版筛选，静态立绘不包含 NPC，导出范围以本地包体为准。

## 补全立绘、背景与缩略图

画廊优先显示船坞图（`shipyardicon`），工作台列表优先显示方形头像（`squareicon`）。静态立绘选中后会在后台合成高清预览。过场、剧情和登录图的预览直接读取对应的图片资源。

游戏会把部分立绘图层、背景和头像放在原始 APK 中。只复制数据目录时，可能看得到立绘名称，却缺少绘制主图的贴图。工具优先读取 `files/AssetBundles` 中已下载的文件，再从同一游戏包的 APK 补读缺少的素材。把原始 APK 保持原样放好即可，无需解压或安装。

```text
游戏包根目录/
├─ files/
│  └─ AssetBundles/
└─ 安装包/
   └─ base.apk
```

`base.apk` 也可以直接放在游戏包根目录。放好后，点击「更换目录」选择游戏包根目录，或在已导入的目录上点击「识别」重新扫描。工具内的「目录指南」也提供这一示例。

## 怎样查看结果

- 如果提示主图完全透明，工具会停止发布该项并保留已有成品。请补齐对应版本的游戏资源和 APK，重新识别后重试。
- 分层导出时，重名图层会依次加上 `_2`、`_3` 等后缀。主图仍按预制体中的绘制顺序合成。

- **Live2D** 可在 Cubism Viewer 打开 `<皮肤名>.model3.json`。动作事件、可识别的转场及未匹配的绑定可在 `manifest.json` 查看。游戏里的点击、拖拽和语音互动依赖对应的播放逻辑。
- **Spine** 请使用与骨骼文件版本相符的查看器。多层模型可参考 `parts.json` 组装。
- **已导出（有说明）** 表示产物已写入。点击队列的「需关注」可查看说明。Live2D 源动作中若存在空动作、缺少目标编号或预制体路径的绑定，`manifest.json` 的 `binding_summary` 会列出涉及动作数、未匹配绑定数、缺少的编号和受影响的默认待机文件。单个动作的明细见 `binding_diagnostics`。原始动作保留在 `AnimationClip/`，未匹配绑定不会猜测改绑。此提示本身不能证明播放时有可见缺失。
- **背景和登录图** 直接保存为 PNG，同一资源包的多张图追加 `~2`、`~3` 等后缀。部分开屏画面由游戏以视频播放。

<details>
<summary>命令行与源码运行</summary>

```powershell
.\PaintingRestore-CLI.exe --asset-type live2d --bundles "D:\Game\files\AssetBundles" --out "D:\Exports" --only nabulesi_3
```

`--asset-type` 还支持 `painting`、`spine`、`background` 和 `startup`。运行 `--help` 查看完整参数。

从源码运行需要 Python 3.12。

```sh
python -m pip install -r requirements.txt
python al_restore.py --gui
python -m unittest discover -s tests
```

[构建说明](AGENTS.md) · [更新记录](CHANGELOG.md)

</details>

## 从源码运行

在 Windows x64 上安装 Python 3.12，进入项目目录后执行以下 PowerShell 命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe al_restore.py --gui
```

命令行参数见 `python al_restore.py --help`。提交问题时请附程序版本、复现步骤及脱敏日志，不要上传游戏文件或个人路径。

## 使用许可

工具免费供个人非商业使用。便携包附有项目许可及第三方许可；输入游戏资源和含游戏素材的导出内容遵循相应权利人的授权。立绘图层的拼合思路参考了 ALPA。 [项目许可](LICENSE) · [ALPA](https://github.com/Deficuet/AzurLanePaintingAnalysis-Kt)

## English

**Azur Lane Painting Restore** reconstructs static paintings and expressions from local game files and exports Spine, Live2D, story and loading assets, and static login images. The Windows x64 ZIP includes a Simplified Chinese desktop app and a CLI. Extract the whole ZIP, launch `PaintingRestore.exe`, and choose the package folder, `files`, or `AssetBundles`. The app can also read built-in assets from an intact `base.apk` in the package folder or its `安装包` subfolder. Switch between Gallery and Workbench to preview static paintings, change expressions, toggle available layers and save a separate transparent PNG. Use local snapshots without an emulator, or sync the Chinese game client from MuMu. Incremental export skips unchanged items with complete outputs. Live2D exports now flag unmatched source bindings and identify affected default idle motions. [Download v2.0.1](https://github.com/kisaki-love/BLHX-painting-restore/releases/tag/v2.0.1)
