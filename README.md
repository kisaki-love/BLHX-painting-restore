# 碧蓝航线资源工作台

从本地《碧蓝航线》资源还原静态立绘和表情差分，导出 Spine、Live2D、过场背景和静态登录图。提供中文 Windows x64 便携版，自带运行环境，可直接解压使用。

**[下载 v1.0.1 Windows x64 便携包](https://github.com/kisaki-love/BLHX-painting-restore/releases/download/v1.0.1/PaintingRestore-v1.0.1-windows-x64.zip)** · [本版更新](https://github.com/kisaki-love/BLHX-painting-restore/releases/tag/v1.0.1) · [所有发布](https://github.com/kisaki-love/BLHX-painting-restore/releases) · [English](#english)

**仅供个人非商业学习与交流。** 请使用有权处理的本地文件，未经许可不得商用。工具不附带游戏资源。

本版修复部分立绘导出时内存不足、重名图层丢失和空白主图覆盖已有文件的问题。静态立绘扫描和导出不包含 NPC。

## 三步开始

1. **解压**整份 ZIP，双击 `PaintingRestore.exe`。保留同目录的 `_internal` 文件夹。
2. **导入**本地游戏包根目录、`files` 或 `AssetBundles`。可拖入文件夹，也可粘贴路径后按 Enter。顶部的 **目录指南** 有路径示例。
3. **在左侧选资源类型**，中间搜索并勾选，底部设定输出目录并开始导出。队列里可打开实际产物、取消本批或重试未完成的资源。

![Windows 工作台及顶部的目录指南按钮](docs/界面.png)

## 可以导出什么

| 资源 | 输出 |
| --- | --- |
| **静态立绘** | 透明 PNG 主图、表情差分、可选分层 PNG，另有素材检查入口。 |
| **Spine 动态立绘** | 骨骼、图集和贴图。多层模型的顺序、变换与初始动作记录在 `parts.json`。 |
| **Live2D 模型** | `.model3.json`、`.moc3`、贴图、原始 Unity 动作和转换后的 Cubism 动作。 |
| **过场与剧情** | 剧情场景、剧情地图底图、画廊原图、可作为加载图的一格漫画及加载贴图。 |
| **启动与登录** | 静态登录背景、游戏标志及包体内可用的更新背景。 |

搜索和勾选按资源类型保留。资源列表按原版筛选，导出范围以本地包体为准。

## 补全立绘、背景与缩略图

角色列表的缩略图来自游戏的方形头像（`squareicon`）。右侧详情优先用船坞图（`shipyardicon`），缺失时使用方形头像。过场、剧情和登录图的预览直接读取对应的图片资源。

游戏会把部分立绘图层、背景和头像放在原始 APK 中。只复制数据目录时，可能看得到立绘名称，却缺少绘制主图的贴图。工具优先读取 `files/AssetBundles` 中已下载的文件，再从同一游戏包的 APK 补读缺少的素材。把原始 APK 保持原样放好即可，无需解压或安装。

```text
游戏包根目录/
├─ files/
│  └─ AssetBundles/
└─ 安装包/
   └─ base.apk
```

`base.apk` 也可以直接放在游戏包根目录。放好后，点击「更换目录…」选择游戏包根目录，或在已导入的目录上点击「识别」重新扫描。工具内的「目录指南」也提供这一示例。

## 怎样查看结果

- 如果提示主图完全透明，工具会停止发布该项并保留已有成品。请补齐对应版本的游戏资源和 APK，重新识别后重试。
- 分层导出时，重名图层会依次加上 `_2`、`_3` 等后缀。主图仍按预制体中的绘制顺序合成。

- **Live2D** 可在 Cubism Viewer 打开 `<皮肤名>.model3.json`。动作事件、可识别的转场及未匹配的绑定可在 `manifest.json` 查看。游戏里的点击、拖拽和语音互动依赖对应的播放逻辑。
- **Spine** 请使用与骨骼文件版本相符的查看器。多层模型可参考 `parts.json` 组装。
- **已导出（有说明）** 表示产物已写入，导出队列中有需要留意的播放配置等说明。经核实的空动作和源模型没有对应目标的轨道记录在 `manifest.json`。批量处理时，可以优先查看「部分完成」和「失败」的条目。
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

**Azur Lane Painting Restore** reconstructs static paintings and expressions from local game files and exports Spine, Live2D, story and loading assets, and static login images. The Windows x64 ZIP includes a Simplified Chinese desktop app and a CLI. Extract the whole ZIP, launch `PaintingRestore.exe`, and choose the package folder, `files`, or `AssetBundles`. The app can also read built-in assets from an intact `base.apk` in the package folder or its `安装包` subfolder. [Download v1.0.1](https://github.com/kisaki-love/BLHX-painting-restore/releases/tag/v1.0.1)
