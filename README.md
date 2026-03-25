# cli_runner

通用 CLI 流式输出运行库。将 Claude、Codex、Gemini 三个 CLI 工具的共性逻辑（子进程管理、stderr 捕获、UTF-8 stdout 解析、超时看门狗、工具去重、文本累积）抽取为统一的适配器架构。

## 安装

### 前置要求

- Python 3.10+
- 已安装对应的 CLI 工具（[Claude CLI](https://docs.anthropic.com/en/docs/claude-code)、[Gemini CLI](https://github.com/google-gemini/gemini-cli) 等）

### 一键安装（推荐）

安装脚本会自动创建 venv、安装依赖，并注册为系统服务（开机/登录自启）。

**Linux / macOS：**

```bash
git clone https://github.com/thimper/cli-runner.git
cd cli-runner
./scripts/install.sh
```

**Windows（PowerShell）：**

```powershell
git clone https://github.com/thimper/cli-runner.git
cd cli-runner
.\scripts\install.ps1
```

安装完成后，服务默认运行在 `http://127.0.0.1:3456`。

### 安装选项

```bash
# 自定义监听地址和端口
./scripts/install.sh --host=0.0.0.0 --port=8080

# 仅安装依赖，不注册服务
./scripts/install.sh --no-service
```

### 手动安装

```bash
python3 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[server]"

# 手动启动
python -m cli_runner.server --host 127.0.0.1 --port 3456
```

### 服务管理

| 平台 | 服务方式 | 常用命令 |
|---|---|---|
| Linux | systemd user service | `systemctl --user status cli-runner` |
| macOS | launchd LaunchAgent | `launchctl print gui/$(id -u)/com.cli-runner.server` |
| Windows | Task Scheduler | `Get-ScheduledTask -TaskName cli-runner-server` |

### 卸载

```bash
# Linux / macOS
./scripts/uninstall.sh          # 移除服务
./scripts/uninstall.sh --purge  # 同时删除 .venv

# Windows
.\scripts\uninstall.ps1
.\scripts\uninstall.ps1 -Purge
```

## 快速开始

```python
from cli_runner import CLIRunner, CLIConfig, EventType
from cli_runner.adapters import ClaudeAdapter

def on_event(event_type, event):
    if event_type == EventType.TEXT:
        print(event.text, end="", flush=True)
    elif event_type == EventType.TOOL_USE:
        print(f"\n[Tool] {event.tool_name}: {event.path}")
    elif event_type == EventType.DONE:
        print(f"\n--- Done (exit={event.exit_code}) ---")

runner = CLIRunner(ClaudeAdapter(), callback=on_event)
done = runner.run(CLIConfig(
    prompt="Write a hello world in Python",
    cwd="/tmp",
    model="opus",
))
print(f"Session: {done.session_id}")
print(f"Full text: {done.accumulated_text}")
```

## 架构概览

```
┌─────────────────────────────────────────────┐
│                  CLIRunner                   │
│  (编排器: 事件分发 / tool_id 去重 / 文本累积)  │
├──────────┬──────────────┬───────────────────┤
│ Adapter  │ Subprocess   │    Watchdog       │
│ (解析)   │ Runner(进程) │   (超时看门狗)     │
└──────────┴──────────────┴───────────────────┘
```

- **CLIRunner** — 核心编排器，串联适配器 + 子进程 + 看门狗
- **CLIAdapter** — Protocol 接口，每个 CLI 工具实现一个适配器
- **SubprocessRunner** — 子进程生命周期管理（spawn/pipe/drain/cancel）
- **Watchdog** — 启动超时 + 空闲超时检测

## 核心 API

### CLIConfig — 运行配置

```python
@dataclass
class CLIConfig:
    prompt: str                          # 发送给 CLI 的提示词
    cwd: str = os.getcwd()              # 工作目录
    session_id: str | None = None       # 会话 ID（用于 resume）
    model: str | None = None            # 模型名称
    extra_args: list[str] = []          # 额外命令行参数
    env: dict[str, str] | None = None   # 额外环境变量
    startup_timeout: float = 90.0       # 启动超时（秒），无输出则 kill
    stale_timeout: float = 300.0        # 空闲超时（秒），无新输出则 kill
    large_line_threshold: int = 50_000  # 大行阈值（字节），超过用轻量解析
```

### CLIRunner — 编排器

```python
runner = CLIRunner(adapter, callback)

# 同步运行，逐事件回调
done = runner.run(config)

# 取消正在运行的进程
runner.cancel()

# 访问底层 subprocess.Popen（可用于外部进程跟踪）
runner.process
```

### EventType — 事件类型

| 事件类型 | 事件类 | 说明 |
|---|---|---|
| `INIT` | `InitEvent` | CLI 初始化完成，包含 `session_id` |
| `TEXT` | `TextEvent` | 文本输出（增量），`text` 字段 |
| `TOOL_USE` | `ToolUseEvent` | 工具调用，`tool_id` / `tool_name` / `parameters` / `path` |
| `TOOL_RESULT` | `ToolResultEvent` | 工具执行结果 |
| `ERROR` | `ErrorEvent` | 错误信息 |
| `RESULT` | `ResultEvent` | CLI 最终结果汇总 |
| `DONE` | `DoneEvent` | 运行结束，包含完整累积文本、退出码、stderr 等 |

### DoneEvent — 运行结束摘要

```python
@dataclass
class DoneEvent:
    accumulated_text: str           # 完整累积文本
    session_id: str | None          # 会话 ID（可用于 resume）
    exit_code: int | None           # 进程退出码
    cancelled: bool                 # 是否被取消
    timed_out: bool                 # 是否超时
    stderr_lines: list[str]         # stderr 捕获的行
    file_changes: list[dict]        # 文件操作记录 [{type, path, parameters}]
```

## 三个适配器

### ClaudeAdapter

```python
from cli_runner.adapters import ClaudeAdapter

adapter = ClaudeAdapter()
runner = CLIRunner(adapter, callback=on_event)
done = runner.run(CLIConfig(
    prompt="Refactor this function",
    cwd="/my/project",
    model="opus",
    session_id="sess-abc",                    # --resume sess-abc
    extra_args=["--allowedTools", "Edit,Write"],  # 额外参数
))
```

生成的命令：`claude -p --verbose --output-format stream-json --model opus --allowedTools Edit,Write --resume sess-abc -- "Refactor this function"`

特点：
- 支持大行优化（>50KB）：用 regex 从 head 提取文本、从 tail 提取 tool_use，避免对巨大 JSON 行做完整 `json.loads()`
- 解析 `system.subtype=init` 获取 session_id
- 解析 `assistant.message.content[]` 中的 `text` 和 `tool_use` 块

### CodexAdapter

```python
from cli_runner.adapters import CodexAdapter

adapter = CodexAdapter()
runner = CLIRunner(adapter, callback=on_event)
done = runner.run(CLIConfig(
    prompt="Fix the failing tests",
    cwd="/my/project",
    model="o4-mini",
    session_id="thread-xyz",   # resume thread-xyz（位置参数）
))
```

生成的命令：`codex exec -m o4-mini --dangerously-bypass-approvals-and-sandbox --json resume thread-xyz "Fix the failing tests"`

特点：
- **累积→增量文本转换**：Codex 的 `item.updated` 事件中 `text` 是累积的，适配器内部按 `item_id` 跟踪已输出长度，只 yield 增量部分
- 解析 `thread.started` 获取 `thread_id` 作为 session_id
- 解析 `command_execution`（bash 工具）和 `file_change`（文件操作）

### GeminiAdapter

```python
from cli_runner.adapters import GeminiAdapter

adapter = GeminiAdapter()
runner = CLIRunner(adapter, callback=on_event)
done = runner.run(CLIConfig(
    prompt="Explain this code",
    cwd="/my/project",
    model="gemini-2.5-pro",
    session_id="gem-sess",     # --resume gem-sess
    startup_timeout=60.0,      # Gemini 可能启动慢
    stale_timeout=180.0,
))
```

生成的命令：`gemini --prompt "Explain this code" --output-format stream-json --yolo --resume gem-sess -m gemini-2.5-pro`

特点：
- **累积文本检测**：自动检测非 delta 模式下的累积文本，只 yield 新增部分
- 解析 `type=init` 获取 session_id
- 解析 `tool_use` / `tool_result` / `error` / `result` 顶层事件

## 内置功能（CLIRunner 自动处理）

这些逻辑在 CLIRunner 内部，不需要适配器关心：

1. **tool_id 去重** — 相同 `tool_id` 的 `TOOL_USE` 事件只回调一次
2. **文本累积** — 所有 `TEXT` 事件的文本自动拼接到 `DoneEvent.accumulated_text`
3. **session_id 捕获** — 从 `INIT` 事件中自动提取，写入 `DoneEvent.session_id`
4. **file_changes 收集** — 从 `TOOL_USE` 事件中自动收集文件操作记录
5. **大行路由** — `len(line) > config.large_line_threshold` 时调用 `adapter.parse_large_line()` 而非 `parse_line()`
6. **超时看门狗** — 自动启动，收到输出时自动 ping，超时自动 kill
7. **stderr 捕获** — 后台线程持续读取 stderr，完成后写入 `DoneEvent.stderr_lines`

## 自定义适配器

实现 `CLIAdapter` Protocol 即可：

```python
from cli_runner import CLIAdapter, CLIConfig, CLIEvent, EventType, TextEvent

class MyAdapter:
    name = "MyCLI"

    def build_command(self, config: CLIConfig) -> list[str]:
        return ["my-cli", "--prompt", config.prompt]

    def parse_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        # 解析一行 stdout 输出，yield 事件
        import json
        data = json.loads(line)
        if data.get("type") == "text":
            yield EventType.TEXT, TextEvent(text=data["content"])

    def parse_large_line(self, line: str) -> Iterator[tuple[EventType, CLIEvent]]:
        # 大行可以用轻量解析，或直接回退
        yield from self.parse_line(line)
```

## 底层组件（可独立使用）

### SubprocessRunner

```python
from cli_runner import SubprocessRunner

runner = SubprocessRunner()
proc = runner.start(["echo", "hello"], cwd="/tmp", label="Echo")

for line in runner.stdout_lines():
    print(line.strip())

runner.wait()
print(f"stderr: {runner.stderr_lines}")
print(f"exit: {proc.returncode}")
runner.cleanup()

# 取消运行中的进程（SIGTERM → 5s → SIGKILL）
runner.cancel()
```

### Watchdog

```python
from cli_runner import Watchdog

def on_timeout(label):
    print(f"Timeout! ({label})")  # label = "startup" 或 "stale"

wd = Watchdog(startup_timeout=30, stale_timeout=120, on_timeout=on_timeout)
wd.start()

# 收到输出时调用 ping() 重置计时器
wd.ping()

# 结束时停止
wd.stop()
```

## 从另一个线程取消

```python
import threading

runner = CLIRunner(ClaudeAdapter(), callback=on_event)

# 在另一个线程中运行
t = threading.Thread(target=runner.run, args=(config,))
t.start()

# 随时取消
runner.cancel()
t.join()
```

## 运行测试

```bash
python -m pytest cli_runner/tests/ -v
```

测试覆盖：
- 97 个测试，全部通过
- 适配器解析（含大行 regex、累积增量）
- SubprocessRunner 生命周期（mock Popen）
- Watchdog 超时逻辑
- CLIRunner 集成（FakeAdapter 端到端）
