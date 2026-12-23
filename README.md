<div align="center">

# Sztuer

**把文件放到任务旁边，沿着一张图找到每一步的依据。**

Windows 本地项目工作台 · 文件树 · 思维导图 · Excalidraw 流程图

[![Windows x64](https://img.shields.io/badge/Windows-x64-2856c4?style=flat-square)](https://github.com/Aerries95/Sztuer/releases/tag/v1.2)
[![Release](https://img.shields.io/github/v/release/Aerries95/Sztuer?style=flat-square&label=release)](https://github.com/Aerries95/Sztuer/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Aerries95/Sztuer/total?style=flat-square)](https://github.com/Aerries95/Sztuer/releases)

[**下载 Windows 安装包**](https://github.com/Aerries95/Sztuer/releases/download/v1.2/Sztuer-v1.2-x64.msi) · [使用示例](#用一个月的票据试试) · [版本记录](CHANGELOG.md) · [English](README.en.md)

</div>

![Sztuer 记账项目实机界面，左侧是票据和流水文件，右侧是关联任务的思维导图](docs/images/ledger.png)

月底复核一笔印刷费时，收据在图片目录，金额在流水表里，核对意见又记在别处。Sztuer 把这些文件关联到同一个任务。点开「核对流水」，就能查到原件、备注和进度。一个文件可以出现在多个节点上，项目里只保留一份。

## 先记想法，再安排任务

选中节点，按 Tab 写一个子想法，按 Enter 确认。再按 Enter 就能继续添加同级想法。把需要执行的想法转成任务，它才会计入项目进度。

![左右发散导图中，铰链与滑轨通过带有安装尺寸说明的关系线相连](docs/images/mind-map.png)

在画布底部切换布局和连线类型。用分支线组织层级，用关系线标注「共用安装孔」，再用依赖线安排先后顺序。拖动分支时，原来关联的图纸仍在项目文件夹里。

## 三分钟上手

1. 下载 [Sztuer 1.2 x64](https://github.com/Aerries95/Sztuer/releases/download/v1.2/Sztuer-v1.2-x64.msi)，在 Windows 上双击安装。首次运行可直接体验内置示例项目。
2. 新建项目，拖入文件夹。在思维导图的工具栏选择「按目录生成导图」，文件夹生成分支，单个文件留在关联列表中。
3. 切到「流程图」，从左侧拖入需要的任务。画箭头尝试不同方案，确认先后关系后再右键选择「设为前置依赖」。

> 从早期版本升级时，建议在「设置 → 项目版本」保存快照，再从系统托盘退出 Sztuer。安装完成后从桌面快捷方式打开。当前 Windows 内部版本为 1.2.0。

## 用一个月的票据试试

以下四张图都由应用在独立示例项目里运行时截取。演示收据和金额为虚构数据。你可以用自己的票据照片、CSV 和核对记录复现这个流程。

### 01 · 把原件挂在支出旁边

选择「印刷费收据.png」，右侧可以看见打样 64 元、印刷 192 元、装订 32 元，合计 288 元。从「关联节点」直接回到印刷支出。再加一张 68 元的文具收据，本月待核对金额就是 356 元。

![在文件树中选择收据，右侧显示原图、备注和关联任务](docs/images/receipt.png)

### 02 · 把返工路线画出来

新画板默认留白。用菱形画出「金额一致？」这一判断点。如果金额不符，沿上方箭头回去补收据。普通箭头允许回路。将连线设为项目前置依赖时，Sztuer 会检查是否形成循环。

![使用 Excalidraw 推演从收集票据到月结的路径，返工线回到收集票据](docs/images/reconcile.png)

### 03 · 留下复核依据

「核对流水」挂着流水表与核对记录。审核人可以打开文件、补充说明、勾选验收条件，再把状态改为完成。需要交付时，先查看导出清单，选择是否包含隐藏项。

![深色模式显示审核中的任务、关联文件和验收条件](docs/images/review.png)

## 常用操作

| 你想做的事 | 在 Sztuer 里 |
| --- | --- |
| 整理项目文件 | 拖放导入、双击打开、预览图片与文档、按名称搜索、添加备注 |
| 暂时收起草稿 | 使用软件内隐藏或系统隐藏。隐藏是可见性设置，不能用于保密 |
| 比较不同方案 | 同一项目建多张画板，复用任务，分别保存布局、缩放和视野 |
| 把草稿变成任务 | 右键矩形、椭圆或菱形，选择「转为项目节点」，再选父节点 |
| 清理流程图 | 在流程图里按 Delete 仅移除画板上的图形。删除项目任务有独立入口 |
| 更改旧图样式 | 选中图形后点「手绘」，或取消选择后对整张画板应用手绘效果 |
| 导出与回退 | 导图和流程图可导出 PNG 或复制图片。项目支持文件夹、ZIP、7z 和 MD5 清单，另可保存项目快照 |

## 本地数据和可选连接

文件管理与绘图可离线使用。应用默认把数据保存在 `%LOCALAPPDATA%\IsleAtlas`，其中包括项目数据库、文件及版本历史。迁移前请从托盘退出程序并备份整个目录。导出文件包适合交付资料，迁移应用状态需要完整数据目录。

- **DeepSeek** 在设置里单独配置。主动提问时会发送请求、可见项目上下文及选定的附件内容。处理敏感文件前请确认发送范围。
- **MCP** 按项目开启。在设置中选择是否允许读取节点层级、访问流程图，再将连接地址配置到受信任的客户端。连接地址包含访问凭据，请勿公开。

## 从源码运行

适用于 Windows x64。开发环境使用 Rust stable x64、Python 3.14、Node.js 24、Edge WebView2 Runtime、.NET Framework 4.8 和 WiX 6。详细命令见 [构建与测试](docs/BUILD.md)。

```powershell
git clone https://github.com/Aerries95/Sztuer.git
Set-Location Sztuer
python -m pip install -r requirements.txt
npm.cmd --prefix editor ci
powershell.exe -NoProfile -File tools/build-flow.ps1
```

安装包在 `dist/Sztuer-v1.2-x64.msi`。在 [Releases](https://github.com/Aerries95/Sztuer/releases) 可获取安装包和 SHA-256 校验文件。

## 反馈与致谢

欢迎[提交问题](https://github.com/Aerries95/Sztuer/issues/new)，附上系统版本、复现步骤、预期结果和实际表现。发图前请遮盖文件路径、账目和连接信息。

绘图使用 [Excalidraw](https://github.com/excalidraw/excalidraw) 与 [Rough.js](https://github.com/rough-stuff/rough)。界面借鉴 [Looseleaf](https://github.com/kevintngo/looseleaf) 和 [Plop UI](https://github.com/Snorlark/plop-ui)，中文手写字使用 [小赖字体](https://github.com/lxgw/kose-font)。详见[第三方说明](THIRD_PARTY.md)。
