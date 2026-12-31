# cli-runner Server API 文档

cli-runner Server 提供 OpenAI 兼容的 HTTP API，将请求自动路由到本地 Claude CLI、Codex CLI 或 Gemini CLI 执行。支持流式 (SSE) 和非流式两种响应模式。

## 快速开始

### 安装

```bash
pip install -e ".[server]"
```

### 启动服务

```bash
# 默认监听 127.0.0.1:3456
python -m cli_runner.server

# 自定义主机和端口
python -m cli_runner.server --host 0.0.0.0 --port 8080

# 开发模式（代码变更自动重载）
python -m cli_runner.server --reload
```

### 启动参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--host` | `127.0.0.1` | 监听地址 |
| `--port` | `3456` | 监听端口 |
| `--reload` | `false` | 开发模式，文件变更自动重载 |

---

## API 端点

### `GET /health`

健康检查。

**响应示例：**

```json
{
  "status": "ok",
  "provider": "cli-runner",
  "timestamp": "2026-03-17T08:30:00Z"
}
```

**curl：**

```bash
curl http://127.0.0.1:3456/health
```

---

### `GET /v1/models`

返回可用模型列表，格式与 OpenAI `/v1/models` 一致。包含 Anthropic (Claude)、OpenAI Codex 和 Google (Gemini) 模型。

**响应示例：**

```json
{
  "object": "list",
  "data": [
    { "id": "default", "object": "model", "created": 0, "owned_by": "openai" },
    { "id": "claude-opus-4-6", "object": "model", "created": 0, "owned_by": "anthropic" },
    { "id": "claude-sonnet-4-6", "object": "model", "created": 0, "owned_by": "anthropic" },
    { "id": "claude-haiku-4-5", "object": "model", "created": 0, "owned_by": "anthropic" },
    { "id": "gemini-3.1-pro", "object": "model", "created": 0, "owned_by": "google" },
    { "id": "gemini-3-flash", "object": "model", "created": 0, "owned_by": "google" },
    { "id": "gemini-2.5-pro", "object": "model", "created": 0, "owned_by": "google" },
    { "id": "gemini-2.5-flash", "object": "model", "created": 0, "owned_by": "google" },
    { "id": "codex", "object": "model", "created": 0, "owned_by": "openai" }
  ]
}
```

**curl：**

```bash
curl http://127.0.0.1:3456/v1/models
```

---

### `POST /v1/chat/completions`

聊天补全接口，兼容 OpenAI Chat Completions API。

#### 请求体

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `model` | `string` | 否 | `codex` | 模型标识（见下方「模型名称」）；省略时使用 Codex CLI 默认模型 |
| `messages` | `array` | 是 | — | 消息数组 |
| `stream` | `boolean` | 否 | `false` | 是否启用流式响应 |
| `temperature` | `float` | 否 | `null` | 温度参数（保留字段） |
| `max_tokens` | `integer` | 否 | `null` | 最大 token 数（保留字段） |
| `top_p` | `float` | 否 | `null` | Top-p 采样（保留字段） |
| `frequency_penalty` | `float` | 否 | `null` | 频率惩罚（保留字段） |
| `presence_penalty` | `float` | 否 | `null` | 存在惩罚（保留字段） |
| `user` | `string` | 否 | `null` | 用户标识，用于会话复用 |

#### 消息格式

```json
{
  "role": "system | user | assistant",
  "content": "消息内容"
}
```

消息在发送给 CLI 前会被转换为单条 prompt：

| role | 转换规则 |
|------|----------|
| `system` | `<system>\n{content}\n</system>` |
| `user` | 原文输出 |
| `assistant` | `<previous_response>\n{content}\n</previous_response>` |

#### 模型名称

系统根据 `model` 参数自动选择本地 CLI 工具（`claude`、`codex` 或 `gemini`）：

| 输入值 | 路由到 | 备注 |
|--------|--------|------|
| `claude-opus-4-6` | `claude --model opus` | |
| `claude-sonnet-4-6` | `claude --model sonnet` | |
| `claude-haiku-4-5` | `claude --model haiku` | |
| `gemini-3.1-pro` | `gemini --model 3.1-pro` | |
| `gemini-3-flash` | `gemini --model 3-flash` | |
| `gemini-2.5-pro` | `gemini --model 2.5-pro` | |
| `gemini-2.5-flash` | `gemini --model 2.5-flash` | |
| `codex` | `codex exec` | Codex CLI 默认模型 |
| `default` | `codex exec` | Codex CLI 默认模型 |
| `gpt-*` | `codex exec -m gpt-*` | OpenAI 风格模型名 |
| `opus` | `claude --model opus` | 别名 |
| `sonnet` | `claude --model sonnet` | 别名 |
| `haiku` | `claude --model haiku` | 别名 |
| `claude-code-cli/claude-sonnet-4-6` | `claude --model sonnet` | 带前缀格式 |
| `codex/<model>` | `codex exec -m <model>` | 带前缀格式 |
| `openai/<model>` | `codex exec -m <model>` | 带前缀格式 |
| `gemini-cli/gemini-3.1-pro` | `gemini --model 3.1-pro` | 带前缀格式 |

#### 非流式响应

**请求：**

```bash
curl http://127.0.0.1:3456/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {"role": "user", "content": "Hello!"}
    ]
  }'
```

**响应：**

```json
{
  "id": "chatcmpl-a1b2c3d4e5f6...",
  "object": "chat.completion",
  "created": 1710662400,
  "model": "codex",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "Hello! How can I help you today?"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0
  }
}
```

#### 流式响应 (SSE)

**请求：**

```bash
curl http://127.0.0.1:3456/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "codex",
    "messages": [
      {"role": "user", "content": "Hello!"}
    ],
    "stream": true
  }'
```

**响应（Server-Sent Events）：**

```
data: {"id":"chatcmpl-a1b2c3...","object":"chat.completion.chunk","created":1710662400,"model":"codex","choices":[{"index":0,"delta":{"role":"assistant","content":"Hello"},"finish_reason":null}]}

data: {"id":"chatcmpl-a1b2c3...","object":"chat.completion.chunk","created":1710662400,"model":"codex","choices":[{"index":0,"delta":{"content":"! How can"},"finish_reason":null}]}

data: {"id":"chatcmpl-a1b2c3...","object":"chat.completion.chunk","created":1710662400,"model":"codex","choices":[{"index":0,"delta":{"content":" I help you?"},"finish_reason":null}]}

data: {"id":"chatcmpl-a1b2c3...","object":"chat.completion.chunk","created":1710662400,"model":"codex","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}

data: [DONE]
```

流式响应规则：
- 第一个 chunk 的 `delta` 包含 `role: "assistant"`
- 后续 chunk 的 `delta` 只包含 `content`
- 最后一个 chunk 的 `finish_reason` 为 `"stop"`，`delta` 为空对象
- 以 `data: [DONE]` 结束

---

## 会话管理

通过请求体的 `user` 字段实现会话复用：

1. 首次请求携带 `user: "user-123"`，服务端从 CLI 的 INIT 事件中捕获 `session_id`
2. 后续请求使用相同 `user` 值，服务端自动传入 `--resume <session_id>` 参数
3. 会话在内存中保存，24 小时未使用自动过期

```bash
# 首次对话
curl http://127.0.0.1:3456/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "codex",
    "messages": [{"role": "user", "content": "My name is Alice."}],
    "user": "user-123"
  }'

# 继续对话（自动复用会话）
curl http://127.0.0.1:3456/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "codex",
    "messages": [{"role": "user", "content": "What is my name?"}],
    "user": "user-123"
  }'
```

---

## 与 OpenAI SDK 集成

由于 API 格式兼容，可直接使用 OpenAI 官方 SDK：

### Python

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:3456/v1",
    api_key="not-needed",  # 本地服务无需 API key
)

# 非流式
response = client.chat.completions.create(
    model="codex",
    messages=[{"role": "user", "content": "Hello!"}],
)
print(response.choices[0].message.content)

# 流式
stream = client.chat.completions.create(
    model="codex",
    messages=[{"role": "user", "content": "Write a haiku."}],
    stream=True,
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="")
```

### TypeScript / JavaScript

```typescript
import OpenAI from "openai";

const client = new OpenAI({
  baseURL: "http://127.0.0.1:3456/v1",
  apiKey: "not-needed",
});

const response = await client.chat.completions.create({
  model: "codex",
  messages: [{ role: "user", content: "Hello!" }],
});
console.log(response.choices[0].message.content);
```

---

## 错误处理

### 请求体校验失败

缺少必填字段或类型不匹配时返回 `422 Unprocessable Entity`，包含 Pydantic 验证错误详情。

---

## 架构说明

```
Client (OpenAI SDK / curl)
  │
  ▼
FastAPI Server (:3456)
  │
  ├─ /health              → 健康检查
  ├─ /v1/models           → 静态模型列表
  └─ /v1/chat/completions → 核心端点
       │
       ├─ model_registry   解析模型名 → CLI 参数
       ├─ message_formatter 转换消息格式
       ├─ session_manager   会话复用
       │
       ▼
  CLIRunner (线程池)
       │
       ├─ ClaudeAdapter    (owned_by == 'anthropic') 构建 claude 命令
       ├─ CodexAdapter     (owned_by == 'openai') 构建 codex 命令
       ├─ GeminiAdapter    (owned_by == 'google') 构建 gemini 命令
       ├─ SubprocessRunner  执行子进程
       └─ callback → Queue → async generator → SSE
```

流式请求的数据流：
1. `CLIRunner.run()` 在 `asyncio.to_thread` 线程池中执行
2. CLI 的 JSON 流输出经对应 Adapter 解析为 `TextEvent`
3. callback 将文本增量放入 `queue.Queue`
4. async generator 通过 `run_in_executor(None, queue.get)` 异步读取
5. 转换为 OpenAI chunk 格式后作为 SSE 事件发送
6. 客户端断开时调用 `runner.cancel()` 终止子进程

---

## 自动生成文档

FastAPI 自带交互式 API 文档，启动服务后访问：

- **Swagger UI：** http://127.0.0.1:3456/docs
- **ReDoc：** http://127.0.0.1:3456/redoc
