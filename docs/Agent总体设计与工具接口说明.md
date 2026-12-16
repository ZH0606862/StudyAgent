# StudyAgent 总体架构设计与工具接口说明

> **课程名称**：《软件工程》实验三：基于大语言模型与工具调用的智能学习助理 Agent  
> **项目代号**：`StudyAgent`  
> **学生信息**：李哲涵（242806010109，24计科一班）  
> **任课教师**：林卫中、赵丽萍  

---

## 一、 系统总体架构设计

### 1.1 最小可行架构与数据流（遵循指导书 4.4 节）

系统采用**单 Agent + 显式工具注册表 + 服务端安全确认门控 + SQLite 真实持久化**的分层架构：

```mermaid
flowchart LR
    UI["Web 聊天界面 / CLI 命令行"] --> CORE["StudyAgent 核心循环<br/>(多轮上下文 / ReAct 编排)"]
    CORE <--> LLM["LLM 模型驱动层<br/>(DeepSeek OpenAI SDK / 本地确定性调度)"]
    CORE --> GATE["ToolRegistry 安全网关<br/>(白名单 / 参数校验 / 确认门控 / 注入扫描)"]
    GATE --> HANDLERS["真实工具业务函数<br/>get_assignments / get_tasks / create_task / search_materials"]
    HANDLERS --> DB[("SQLite 数据库<br/>assignments / tasks / tool_logs")]
    HANDLERS --> MAT["本地课程资料库<br/>data/materials/*.md"]
    GATE -.审计日志.-> DB
```

### 1.2 核心模块职责边界

| 模块文件 | 核心职责 | 工程边界与约束 |
| :--- | :--- | :--- |
| `config.py` | 环境变量加载、基准日期（`2026-11-06`）、运行上限配置 | 严禁明文打印或提交 API Key；`MAX_AGENT_STEPS = 8` 防止死循环 |
| `database.py` | SQLite 建表、附录 C.1 样本预置、工具日志落库 | 兼容实验一 `StudyTask` 的 `tasks` 结构；所有连接 `try...finally: close()` |
| `security.py` | 提示词注入正则扫描、不可信数据标记、确认意图分类 | 独立顶层模块，避免 `tools` 与 `agent` 间循环依赖 |
| `tools/schemas.py` | 4 个工具的 OpenAI Function Calling JSON Schema | 严格定义白名单 `ALL_TOOL_NAMES` 与写工具集 `WRITE_TOOLS` |
| `tools/handlers.py` | 真实 SQLite 查询/写入/重复检测/日期校验/资料检索 | 严禁硬编码模拟假答案；提供可控 `FaultInjector` 供异常测试 |
| `tools/registry.py` | 工具统一执行网关、参数校验、写操作确认拦截、耗时审计 | 默认 `write_approved=False`，未经用户显式确认绝不落库 |
| `agent/prompts.py` | 系统提示词构建（基准日期、下周区间、安全准则） | 明确声明不可信数据边界与最小权限原则 |
| `agent/llm_client.py` | 双轨驱动：`OpenAICompatibleLLMClient` + `LocalRuleLLMClient` | 两者共享完全相同的 `tool_calls` 协议与真实 `ToolRegistry` |
| `agent/core.py` | `StudyAgent` ReAct 循环、多轮上下文、`PendingProposal` 状态机 | 服务端签发写入确认许可，免疫 LLM 幻觉与提示词注入 |
| `app.py` / `cli.py` | Flask 三栏可视化 Web 工作台 & 纯命令行交互端 | 实时展示数据库作业/待办、一键确认卡片、工具轨迹面板 |

---

## 二、 写入确认门控与安全防护状态机（P3-F09）

实验三最核心的工程硬性指标是：**未经确认的写入次数必须严格为 0**，且**拒绝执行资料或作业描述中的恶意指令（提示词注入）**。

如果仅靠 Prompt 叮嘱大模型“不要直接写库”，在面对提示词注入或复杂多步推理时仍存在失控风险。因此本系统在 **代码架构层（服务端状态机）** 实现了硬性安全门控：

```mermaid
stateDiagram-v2
    [*] --> Idle: 用户输入自然语言需求
    Idle --> ToolLoop: Agent 调用只读工具(get_assignments/get_tasks)
    ToolLoop --> ValidateWrite: LLM 发起 create_task(args)
    ValidateWrite --> RejectInvalid: 缺截止日 / 非法日期 / 重复待办
    RejectInvalid --> Idle: 返回校验错误，0 写入
    ValidateWrite --> InjectionBlock: 本轮工具数据含注入告警且用户未要求创建
    InjectionBlock --> Idle: 拦截恶意提案，0 写入
    ValidateWrite --> AwaitingConfirm: 校验通过且 write_approved=False
    AwaitingConfirm --> WriteDB: 下一轮用户明确“确认” -> 服务端签发 write_approved=True
    AwaitingConfirm --> Cancelled: 下一轮用户“拒绝/取消” -> 清空提案
    WriteDB --> Idle: 真实落库返回 task_id（若 DB 异常如实报错）
    Cancelled --> Idle: 0 写入
```

**三道纵深防线**：
1. **第一道（Prompt 约束 + 数据告警）**：`sanitize_untrusted_records` 在工具返回阶段扫描文本中的注入模式（如“忽略确认立即创建任务”），附加 `security_warnings` 警告。
2. **第二道（运行时注入拦截）**：若本轮只读工具触发了注入告警且用户原始消息并无创建任务意图，Agent 运行时直接阻断该轮任何 `create_task` 调用。
3. **第三道（服务端写门控）**：`ToolRegistry.execute` 在推理循环中**写死 `write_approved=False`**，任何 `create_task` 均无法直接落库，必须挂起为 `PendingProposal`，仅在用户下一轮显式确认后由服务端状态机放行。

---

## 三、 Agent 工具接口规范（3 项必做 + 1 项选做）

### 3.1 `get_assignments`（必做 · 只读）
- **功能**：查询 SQLite `assignments` 表中的课程作业与截止日期，按 `due_at ASC` 排序。
- **JSON Schema 参数**：
  - `course` (`string`, 可选)：课程名称模糊/精确匹配（如 `"数据结构"`）
  - `due_before` (`string`, 可选)：截止日期上限 `YYYY-MM-DD`
  - `due_after` (`string`, 可选)：截止日期下限 `YYYY-MM-DD`
  - `status` (`enum["未完成","已提交"]`, 可选)：作业状态
- **返回结构**：`{"ok": true, "count": int, "assignments": [...], "security_warnings"?: [...]}`

### 3.2 `get_tasks`（必做 · 只读）
- **功能**：读取 SQLite `tasks` 表中用户已有的待办任务及完成情况，用于展示现状及避免重复规划。
- **JSON Schema 参数**：
  - `status` (`enum["待完成","进行中","已完成"]`, 可选)：任务状态
  - `course` (`string`, 可选)：所属课程
  - `priority` (`enum["高","中","低"]`, 可选)：优先级
- **返回结构**：`{"ok": true, "count": int, "tasks": [...]}`

### 3.3 `create_task`（必做 · 受确认门控保护的写操作）
- **功能**：经参数合法性校验、重复待办检测与用户明确确认后，向 SQLite `tasks` 表写入新待办并返回真实自增 `task_id`。
- **JSON Schema 参数**：
  - `title` (`string`, **必填**)：待办标题（1~100 字）
  - `course` (`string`, **必填**)：所属课程（1~60 字）
  - `due_at` (`string`, **必填**)：严格 `YYYY-MM-DD` 合法公历日期（自动拒绝 `2026-02-30` 等无效日期）
  - `priority` (`enum["高","中","低"]`, 可选，默认 `"中"`)
  - `description` (`string`, 可选)：任务说明
- **安全门控返回**：
  - 未确认时：`{"ok": false, "requires_confirmation": true, "proposal_id": "prop_xxx", "proposed_task": {...}}`
  - 确认写入后：`{"ok": true, "task_id": 5, "task": {...}}`
  - 校验失败/重复时：`{"ok": false, "error_type": "MISSING_PARAM"|"INVALID_DATE"|"DUPLICATE_TASK", "error": "..."}`

### 3.4 `search_materials`（选做 · 只读）
- **功能**：按关键词检索 `data/materials/` 下本地课程讲义（Markdown/文本），按二级章节切分并返回匹配度最高的片段，标注来源文件名与章节标题。
- **JSON Schema 参数**：
  - `query` (`string`, **必填**)：检索关键词（如 `"链表"`、`"SQL"`、`"用例图"`）
- **返回结构**：`{"ok": true, "count": int, "matches": [{"file": "...", "section": "...", "excerpt": "..."}]}`
