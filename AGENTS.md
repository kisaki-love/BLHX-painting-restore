# 项目约定

- 保留根目录的 `al_restore.py` 和 `check_materials.py` 作为源码入口。应用内部模块放在 `painting_restore/` 并使用包内相对导入。命令行只在启动桌面界面时加载 Qt。
- 桌面端、命令行和便携构建共用 `painting_restore/__init__.py` 中的 `__version__`。
- `painting_restore/tasks.py` 负责扫描、执行和发布。导出先写暂存目录，再由发布流程更新用户目录。用 `python -m unittest discover -s tests` 运行现有测试，无需提供游戏资源。
- 在 Windows x64 上用 Python 3.12 安装 `requirements.txt` 和 `pyinstaller`，运行 `python -m PyInstaller portable.spec`。构建保留图形和命令行两个 EXE、共享 `_internal/` 以及项目许可文件。发布 ZIP 时随包附上实际捆绑组件的第三方许可，存放于 `ThirdPartyLicenses/`。
- 项目自有程序、源码和文档适用根目录的 `LICENSE`。

## 本地开发与提交

- 先看 README.md、LICENSE 和 CHANGELOG.md。执行 git status -sb、git log -3 --oneline、git diff 和 git diff --cached，识别已有修改。只暂存本任务路径和片段，保留他人工作。不要自动重写历史、删除标签或清理用户输出。
- main 从 v1.0.0 开始新历史，功能基线为原 v2.3.8。不要合并旧历史。用独立分支处理大改动。小步提交，中文说明写清用户可见变化。完成后报告测试、提交号和遗留修改。未获发布指令时只在本地工作。
- Windows x64 使用 CPython 3.12。复现发布环境可用 uv venv --python 3.12 和 uv pip sync requirements-build.txt。用 .\.venv\Scripts\python.exe 执行下方命令。requirements.txt 描述运行依赖，requirements-build.txt 固定经过验证的构建环境。不要在含个人依赖的环境中执行 sync。
- 不提交游戏文件、APK、导出物、机器路径、凭据或私人日志。测试使用合成数据。禁止将游戏素材打进便携包或作为测试附件公开。保留第三方署名和原许可，未经作者明确要求不要改动授权范围。

## 版本与发布

1. 普通提交不升版。修复递增补丁位，兼容新功能递增次版本并归零补丁，破坏兼容性的改动递增主版本并归零其余位。版本号不得重复，发布标签用 vX.Y.Z。
2. 从 painting_restore/__init__.py 读取版本。同步 README 中英文链接、CHANGELOG 和必要的截图。不要把 Unity 引擎版本误当成软件版本。不要将版本号写进 LICENSE。
3. 执行 python -m unittest discover -s tests、python al_restore.py --version 和 python al_restore.py --help。渲染、导出、目录识别改动应补回归测试；真实素材只在有授权的本机验证，说明未验证范围。
4. 在干净构建环境运行 python -m PyInstaller --clean portable.spec。portable.spec 自动附带 LICENSE 和 ThirdPartyLicenses。更新 Python、Qt 或其他依赖时逐项核对实际捆绑文件和对应源码、许可、署名，更新 ThirdPartyLicenses/INDEX.txt。保持 Qt 动态库可替换。保留图像专用 UnityPy 构建，检查没有意外包含音频运行库。
5. 完整压缩 dist/PaintingRestore-vX.Y.Z 目录为 PaintingRestore-vX.Y.Z-windows-x64.zip。解压到新目录，检查两个 EXE、_internal、许可及 CLI --version，验证 GUI 启动。用 Get-FileHash 生成 SHA256SUMS.txt。
6. 获授权后确认远端 main 未变化，正常推送并创建指向发布提交的注释标签。先建草稿，核对 ZIP 和校验文件后再发布。检查最新发布页、下载链接及哈希。保留旧发布记录，不要复用标签。
