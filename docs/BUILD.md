# 在 Windows 上构建 Sztuer

在仓库根目录运行以下命令。建议使用 Windows 11 x64、[Rust stable x64](https://rustup.rs/)（使用 MSVC 时安装 Visual Studio C++ 构建工具）、Python 3.14（含 Tk）、Node.js 24 和 WiX 6.0.2。原生窗口使用 Windows 自带的 .NET Framework 4.x 编译器，需要 WPF 与 WebView2 Runtime。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm.cmd --prefix editor ci
dotnet tool install --global wix --version 6.0.2
powershell.exe -NoProfile -File tools/build-flow.ps1
```

已经安装 WiX 时可跳过安装命令。构建会测试并编译 Rust 动态库，复制 XAML、编译原生窗口、生成离线编辑器、打包 EXE，最后创建并校验当前用户的 MSI。WiX 的 ICE91 提示针对按用户安装的目录。本应用安装到当前用户的 Programs 目录。

## 开发与回归

完成一次构建后可直接运行 Python 入口。以下命令将开发数据放在单独目录。

```powershell
$env:ATLAS_HOME = Join-Path $env:TEMP 'Sztuer-development'
python app.py
```

测试使用临时项目。浏览器测试需要本机 Microsoft Edge。

```powershell
cargo test --locked --manifest-path rust-core/Cargo.toml
python tools/check_core.py
python tools/check_mind.py
python tools/check_mind_ui.py
python tools/check_flow.py
python tools/check_editor.py
python tools/verify.py
python tools/check_package.py dist/Sztuer-1.2.0.exe
```

运行 `python tools/screenshots.py` 将使用虚构票据重新生成 `docs/images` 下的四张截图。

修改 Rust 后可单独运行以下命令，再重新启动开发程序。

~~~powershell
cargo build --locked --release --manifest-path rust-core/Cargo.toml
Copy-Item rust-core/target/release/sztuer_core.dll native/bin/ -Force
~~~

## 代码导航

`rust-core/src` 批量计算文件树、隐藏状态、导出清单与节点位置。Python 通过 `sztuer_core.py` 按批次调用动态库，负责数据库事务和磁盘写入。


| 目录或文件 | 负责内容 |
| --- | --- |
| `app.py`、`library.py`、`history.py` | 桌面入口、本地接口、项目文件与快照 |
| `graph_ops.py`、`graph_png.py` | 节点、依赖、布局和导图导出 |
| `ui/`、`editor/` | 工作台、手绘界面与独立 React 编辑区 |
| `flowboards.py`、`flow_agent.py` | 画板存储、版本冲突与流程生成 |
| `assistant_ops.py`、`chatgpt_bridge.py` | 助手操作预览和按项目授权的 MCP 服务 |
| `native/`、`packaging/` | WPF 窗口、托盘、WebView2 与 WiX 安装包 |
