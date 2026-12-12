# 第五轮 · EXE 交互、代码审查与 Release 准备

## 处理流程

双击 EXE 选择媒体，或拖入一个文件，选择新的 SRT/TXT 路径。程序探测轨道后显示文件名、文本轨数、音轨数与输出位置。选择已存在的路径时重新打开保存对话框，避免覆盖原文件。

- 有可用文本字幕和音轨时，按回车优先导出文本，输入 a 可改为转写。存在多条文本轨时默认轨优先，可在命令行用 --stream 指定。图片或烧录字幕仍排除在文本提取范围之外。
- 需要识别时可选音轨，再选通用、中文计算机课、英文课或自定义。课堂预设启用中文、降噪与计算机术语。选择自定义可分别设置语言、模型、降噪、术语提示。
- 转写进度按片段末尾估算。用户此前一次运行中录音长 172.3 秒，最后一次阶段提示为 160 秒，最终导出 42 条。处理耗时 15.9 秒，RTF 约 0.092，约为录音时长的 9.2%。阶段提示不能证明最后几个字是否识别完整，需对照原音末尾检查。
- 成功后显示输出路径并预览前三条。按 1 打开结果，2 打开文件夹，3 处理下一个，回车退出。命令行 probe 和 extract 保留非交互行为。

## 审查与验证

旧版在探测前询问全部识别参数，文本提取用户也要回答。新版将设置移入音频分支。菜单限制合法选项，减少误输入。为支持连续任务，GPU 初始化成功后复用探测结果，避免重复扩展 PATH。冻结版预检从随包 GPU 目录按完整路径加载依赖，纯 CPU 包自动使用 CPU。

9 项自动化测试通过，其中 3 项新增用例覆盖文字直提跳过模型、强制转写与多音轨及错误输入、继续处理后取消选取。交互用例模拟输入和文件选择。仍需在干净 Windows 上手动验收双击、拖放、文件关联和连续处理。

## 本地测试包和公开发布

构建采用 `build.ps1 -DistDir dist/interactive`，保留上一轮生成物。基础包 `SubExtract-CPU-win64.zip` 含两种模型，GPU 包 `SubExtract-GPU-addon-win64.zip` 只包含加速库。两个 ZIP 直接解压到同一父目录后检查 `SubExtract/gpu/` 和 `SubExtract/SubExtract.exe`。GPU 用户需要两个包，CPU 用户只需基础包。

GitHub Releases 允许上传编译产物，每个附件必须小于 2 GiB。发布时选择已验证提交创建标签，将 ZIP 和 SHA-256 校验文件作为附件上传，在发布说明中写明平台、模型、驱动和已知限制。GitHub 自动生成的源码压缩包不含本地模型和 EXE。[大小限制](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) · [发布操作](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)

目前按内部测试包管理。随包 FFmpeg 和 FFprobe 分别为 N-92722-gf22fcd4483、N-89672-g41e51fbcd9，均来自 2018 年，构建参数包含 --enable-gpl 和 --enable-version3。建议换成同一受维护版本，补齐适用许可、版权声明和对应源码获取方式，再复测。还需逐项核实 PyAV 所带库、两种模型和 NVIDIA DLL 的分发条款。现阶段尚未完成公开分发审查。[FFmpeg 官方许可说明](https://ffmpeg.org/legal.html)
