# Sztuer

A local Windows workspace for project files, task maps and editable Excalidraw flowcharts.

[Download 1.0 for Windows x64](https://github.com/Aerries95/Sztuer/releases/download/v1.0/Sztuer-v1.0-x64.msi) · [中文说明](README.md) · [Releases](https://github.com/Aerries95/Sztuer/releases)

![A monthly ledger in Sztuer](docs/images/ledger.png)

Import a folder, turn its subfolders into a mind map, and attach supporting documents to tasks. Each task can appear on several boards without duplicating files. Drag a task onto a flowchart to sketch alternatives. Use the context menu to promote a shape to a task or an arrow to a dependency. Ordinary arrows can loop back for revisions.

![Reconciliation flow with a loop for missing receipts](docs/images/reconcile.png)

The screenshots show the Chinese interface and fictional ledger entries. The app runs locally on Windows x64 with WebView2. Exit via the tray before upgrading. Back up the entire `%LOCALAPPDATA%\IsleAtlas` folder before moving to another PC. DeepSeek and MCP are optional. DeepSeek requests can send selected documents and project context to a remote service. Treat each MCP endpoint as private.

The public version starts at 1.0. Earlier distribution builds carry `legacy-` tags. Their tags contain artifact manifests, not historical source trees. See [build notes](docs/BUILD.md) and [third-party credits](THIRD_PARTY.md).
