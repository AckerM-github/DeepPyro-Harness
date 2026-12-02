# 桌面应用使用指南（pywebview + WebView2）

> **状态**：现行（0.4.0 · 桌面应用） · **层级**：操作指南 · **最后核对**：2026-12-02
> 规格：[spec/web.md](../spec/web.md)。本指南覆盖启动、界面、命令与设置、审批、打包与排错。
> 0.4.0 起不再有浏览器 Web 入口，也不再提供 `python -m deeppyro.web`。

## 1. 启动

桌面应用是一个独立的 `dpyro-desktop.exe`（onedir 分发，Windows）。双击即可：窗口先显示品牌占位页，
内嵌 `WebHost`（FastAPI + uvicorn，回环随机端口）就绪后自动加载会话界面。

开发态：

    uv sync --extra desktop
    uv run dpyro-desktop [--cwd PATH] [--session ID] [--debug]

- `--debug` 打开 WebView2 DevTools；
- `--probe` 无窗口自检：启动内嵌 host、端口就绪后退出 0，供打包/CI 使用；
- `--cwd` 指定默认工作区；双击启动时默认进入"新建会话"，默认工作区取配置中的上次使用目录。

内部仍然是回环 HTTP + 一次性 token：窗口启动时加载 `http://127.0.0.1:<port>/?token=...`，
首屏把 token 换成 HttpOnly cookie，用户不需要看到 URL。只绑 `127.0.0.1`，无 TLS、无远程绑定。

## 2. 界面
（沿用 0.3.0 指南 §2 全文，把"浏览器"改为"窗口"；例如"断线时顶栏出现 reconnecting/offline"
保持不变，因为 EventSource 仍在窗口内运行；"浏览器侧只读展示"→"窗口侧只读展示"）

## 3. 命令与会话目录
（沿用 0.3.0 指南 §3 全文；末尾"留空目录则使用宿主启动时的 --cwd（默认当前目录）"→
"留空目录则使用桌面应用启动时的工作区（双击启动时为上次使用目录）"）

## 4. 设置
（沿用全文；Sessions / Web host 分区名可保留，说明这是内嵌宿主）

## 5. 工具审批
（沿用全文）

## 6. 快捷键
（沿用全文，删除 `Ctrl-C（终端）` 行，桌面版用窗口关闭按钮/`Alt+F4`）

## 7. 打包说明

- 服务器是 FastAPI + uvicorn，只绑回环，运行在桌面应用进程内的后台线程；界面是 React +
  TypeScript + Vite 构建的 SPA，产物提交在 `src/deeppyro/web/ui/static/`（同源提供、无 CDN、
  无外部字体）。
- 桌面版打包：`packaging\build.ps1 -Product desktop` → `packaging/deeppyro-desktop.spec`
  （windowed；**必须收集 `src/deeppyro/web/ui/static/`**，并收集 pywebview/pythonnet/clr_loader
  运行时文件），输出 onedir 的 `DeepPyro` 目录。
- 构建后自检：`dpyro-desktop.exe --probe` 应退出 0。
- 修改前端后必须 `cd web && pnpm install && pnpm build` 并提交产物，否则窗口继续服务旧 bundle。
- 只绑回环且不提供 TLS，请勿把端口转发到局域网/公网。

## 8. 排错

（沿用 0.3.0 指南 §8 表格，替换以下行）
| 页面 401 | 改为：内嵌宿主重启后旧窗口 URL/token 失效；关闭并重开窗口 |
| 503 the web session host is not running | 宿主正在关闭/未启动；重启桌面应用 |
| 状态点 reconnecting / offline | 保留原文，把"浏览器报告离线"→"WebView2 报告离线"；"确认宿主进程还在"→"确认桌面应用仍在运行" |
| 新增行 | 窗口白屏且日志报 WebView2 缺失 | 安装 Microsoft Edge WebView2 Runtime 后重开 |
| 新增行 | 关闭窗口后进程残留 | 已知 0.4.0 边界；到任务管理器结束 dpyro-desktop.exe 并反馈 |
| 新增行 | 双击启动后进入新建会话而非旧会话 | 正常：桌面版无浏览器 URL，默认新会话；用侧栏或 `/resume` 打开历史 |

## 9. 验证

    uv run pytest tests/web tests/desktop -q
    uv run ruff check src/deeppyro/web src/deeppyro/desktop tests/web tests/desktop
    uv run ruff format --check src/deeppyro/web src/deeppyro/desktop tests/web tests/desktop
    uv run dpyro-desktop --probe

安全边界、路由与事件契约见 [spec/web.md](../spec/web.md)。
