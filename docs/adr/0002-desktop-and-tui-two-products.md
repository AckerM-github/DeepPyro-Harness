# ADR 0002：两产品线（TUI + 桌面应用），放弃浏览器 Web 入口

> **状态**：已接受（accepted） · **层级**：架构决策 · **日期**：2026-12-02
> **取代**：ADR 0001 中"Web UI 作为第三入口"的分发形态（D2/D3 的 native 会话与三线主线仍有效）
> **实现版本**：0.4.0

## 背景

0.3.0 的交付形态是**三个入口共享一个 native 运行时**：TUI（`dpyro`）、headless（`--headless`）、
Web UI（`python -m deeppyro.web` + 浏览器，或 TUI 启动页 **F1**）。Web 入口的形态是：

- Python 侧用 FastAPI + uvicorn 在回环随机端口提供 JSON API 与 SSE，token 换 HttpOnly cookie；
- 浏览器侧是 React 19 + TypeScript + Vite 8 单页应用，构建产物提交在
  `src/deeppyro/web/ui/static/`，随 wheel 发布。

这套实现在 0.3.x 验证了"SPA + 事件流"可以承载完整会话 UI，但也暴露了三个产品层问题：

1. **产品线不收敛**：TUI 与 Web 是两个形态，但 Web 没有独立的可分发产物——用户要先有 Python
   环境、再开浏览器、再粘贴带 token 的 URL。对不写代码的用户，这条路径不可用。
2. **入口语义含糊**：F1/F2 让"启动页"承担了产品分流职责，但 F1 是把同一进程改造成 HTTP 宿主，
   与 TUI 的会话生命周期纠缠（splash 装配失败、resume 语义、token URL 打印都在 TUI 里）。
3. **UI 已经就绪，缺的只是壳**：React SPA 与 DSH 风格的视觉语言已完成；把它装进系统 WebView
   即可获得桌面应用，不需要重写 UI，也不需要引入 Chromium 运行时。

## 决策

0.4.0 起，deeppyro 的**可分发产品收敛为两个**，二者共享同一个 `deeppyro` Python 包、同一套
native 会话格式（schema 1）、同一套工具/插件/审批/team 能力：

| 产品 | 产物 | 形态 |
| --- | --- | --- |
| TUI | `dpyro.exe`（console） | Textual 终端界面；启动页为纯品牌页，**按任意键进入**，无 F1/F2 |
| 桌面应用 | `dpyro-desktop.exe`（windowed，onedir） | pywebview 窗口 + WebView2 渲染同一份 React SPA；进程内后台线程运行 `WebHost`（FastAPI + SSE）；对用户不暴露端口与 token |

配套决定的实现约束：

- **删除浏览器 Web 入口**：`python -m deeppyro.web` 不再提供；`deeppyro.web` 保留为**内部库**
  （`WebHost` 是桌面应用的唯一后端入口），不承诺 CLI 兼容。
- **TUI 与桌面完全分离**：TUI 不再 import/启动 web 宿主，`tui/main.py` 的 `"web"` 分支与
  `tui/screens/splash.py` 的 F1 绑定一并删除。
- **headless 仍属于 TUI 产物的一种运行模式**（`dpyro.exe --headless`），不单列为产品。
- **首发平台 Windows**；桌面版以 **onedir** 分发（onefile 在 pythonnet/WebView2 下不稳定，
  且每次启动解压慢、杀软误报高）。
- 桌面版保留现有的安全模型：回环绑定 + 每进程一次性 token + HttpOnly cookie，只是窗口由
  WebView2 承载，用户无需感知。
- 桌面版提供无窗口自检：`dpyro-desktop.exe --probe` 启动内嵌 host、确认端口就绪后退出 0，
  供打包链与 CI 冒烟使用。

## 备选方案与取舍

| 方案 | 优点 | 否决/未采用原因 |
| --- | --- | --- |
| **Tauri 2 + Python sidecar** | 更新/签名/托盘生态成熟；相对 Electron 体积小 | 桌面版需要 Tauri exe + Python sidecar exe + TUI exe，**三个可执行体**，与"两个 exe"目标冲突；引入 Rust + Node 构建链，与"纯 Python、CI 不装 Node"主线冲突。若未来要做安装器/自动更新，可重新评估（届时桌面版变为两个进程） |
| **Electron** | 生态最全 | 自带 Chromium（100MB+）、需 Node 运行时，重量与"本地优先纯 Python"定位冲突 |
| **pytauri（Python 作为 Tauri 后端）** | 单进程、无 sidecar | pyo3 把 Python 嵌进 Tauri runtime，成熟度与 asyncio/Tauri 事件循环集成的风险高；打包链仍是 Rust |
| **保留浏览器 Web + 另加桌面壳（双轨）** | 不破坏现有用户 | 产品线不收敛，维护两套启动/端口/日志路径；本次产品决策明确要求取舍 |
| **原生 UI 重写（Qt/Tk 等）** | 体积最小 | 放弃已完成的 SPA（`App.tsx` 约 39KB、样式约 90KB）与 WebView 能力，工作量高一个量级 |

**选择 pywebview 的核心理由**：桌面产物本身就是一个 Python exe（窗口在主线程，`WebHost` 在
后台线程），TUI 是另一个 console exe，正好两个可执行文件；依赖仅 `pywebview` +
系统 WebView2，不引入 Node/Rust 运行时；`WebHost` 保持不变，未来换壳（Tauri/其它）不需要动后端。

## 后果

**正面**

- 两个清晰的产品：开箱即用的桌面应用 + 终端 TUI，用户不再需要浏览器与 token URL。
- 桌面版观感与 0.3.0 浏览器版一致：WebView2 与 Edge 同内核，同一份 SPA/静态产物。
- TUI 启动路径变简单：splash 不再承担分流，不再有 F1 装配/失败分支。
- `deeppyro.web` 退化为内部库后，公开 API 面收敛（无 `python -m`、无 `--host/--port` 产品语义）。

**代价与风险**

- **体积/启动**：桌面 onedir 预计 60–110MB，冷启动约 2–4s（占位窗口掩盖后端启动）；TUI 保持
  现有 onefile/onedir 行为。
- **运行时依赖**：Windows 需要 WebView2 Runtime（Win11 自带；Win10 1803+ 通常随 Edge 安装）。
  缺失时桌面版给出明确安装提示，不静默失败。
- **平台范围**：Linux 桌面版需要 WebKitGTK，本期不提供；Linux 只发 TUI。
- **失去零安装访问**：CI/远程/容器里不再有浏览器形态；脚本与自动化改用 `--headless` 或
  `--probe`。
- **E2E 迁移**：原有 CDP 驱动真实浏览器的脚本需要改用 WebView2 的 remote debugging
  （`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=...`）。
- **桌面壳功能仍待补**：自动更新、代码签名、单实例、托盘、无边框标题栏不在 0.4.0 范围。

## 破坏性变更清单（0.3.0 → 0.4.0）

1. 删除 TUI 启动页 F1（Web）入口；splash 改为纯品牌页，按任意键进入终端界面。
2. 删除 `python -m deeppyro.web` 产品入口；`deeppyro.web.__main__`/`launch()` 的浏览器打开逻辑移除。
3. `deeppyro.web.launch` 不再是公开启动路径；`WebHost` 仅作为桌面应用的内部库。
4. Web UI 文档改为桌面应用指南；`docs/spec/web.md` 标注 CLI 入口已移除。
5. 分发物从"wheel + 浏览器"变为"两个 exe"（Windows，onedir）；前端静态产物仍需随包分发。
6. 会话/配置格式**不变**：`~/.dpro/` 下的 schema 1 会话、`config.toml`、usage/trace 路径全部兼容，
   0.3.0 用户升级 0.4.0 桌面版后历史会话可继续使用。

## 验收（0.4.0）

- `pytest tests/tui tests/web tests/desktop`、`ruff check`、`ruff format --check`、pyright 棘轮全绿。
- 两个 exe 冒烟：`dpyro.exe --version` / `plugin list`；`dpyro-desktop.exe --probe` 退出 0。
- 人工验收：TUI 无 F1/F2 文案且按任意键进入；桌面窗口能起、流式对话可用、关闭后无残留进程。

## 参考

- [ADR 0001：三线 native agent](0001-three-track-native-agent.md)
- [spec/web.md](../spec/web.md)（宿主规格，CLI 入口已移除）
- [guides/web-ui.md](../guides/web-ui.md)（桌面应用使用指南，文件名保留避免断链）
- [release/0.4.0.md](../release/0.4.0.md)
