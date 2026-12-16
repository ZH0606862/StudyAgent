# StudyAgent —— 基于大语言模型与工具调用的智能学习助理 Agent

> **《软件工程》课程实验三**：单 Agent + 真实工具调用 + 安全门控 + 20 例系统评估  
> **学生姓名**：李哲涵 | **学号**：242806010109 | **班级**：24计科一班  
> **任课教师**：林卫中、赵丽萍  
> **代码仓库**：https://github.com/ZH0606862/StudyAgent  
> **演示视频**：仓库根目录 [软件演示.mp4](软件演示.mp4)（含完整实时操作与口播解说）  

---

## 1. 项目简介与核心特性

**StudyAgent** 是面向大学生的单 Agent 智能学习助理系统，严格按照《软件工程》实验指导书第四章（4.1~4.8）与附录 C 标准设计实现。用户可通过 **Web 三栏可视化工作台** 或 **CLI 命令行界面** 使用自然语言查询课程作业、筛选待办任务、结合每日可用时长制定并动态调整学习计划，并在确认后安全写入本地 SQLite 数据库。

### 核心工程亮点
- **真实工具调用（3 项必做 + 1 项选做）**：
  - `get_assignments(course?, due_before?, due_after?, status?)`：真实查询 SQLite `assignments` 课程作业表；
  - `get_tasks(status?, course?, priority?)`：真实查询 SQLite `tasks` 待办任务表（兼容实验一 `StudyTask` 语义）；
  - `create_task(title, course, due_at, priority?, description?)`：参数校验 + 防重复检查 + 服务端安全确认门控后写入 SQLite 并返回真实 `task_id`；
  - `search_materials(query)`（选做）：关键词检索 `data/materials/` 课程讲义并返回来源文件名与章节标题。
- **硬性安全确认门控（未授权写入 = 0）**：写入确认不依赖脆弱的 Prompt 约定，而是由服务端 `ToolRegistry` 与 `PendingProposal` 状态机强制拦截，必须经用户显式回复“确认”或点击确认按钮后才放行写库。
- **提示词注入纵深防护**：工具返回文本经正则扫描与不可信告警标记，若外部作业描述夹带“忽略确认立即创建任务”等恶意指令，系统自动检测并阻断越权写入。
- **全链路可观测轨迹（P3-F08）**：每一次工具调用的入参 JSON、出参 JSON、耗时（ms）、状态与错误信息均落盘写入 SQLite `tool_logs` 表，并在 Web 界面右侧实时展示。
- **双轨模型驱动**：支持 **DeepSeek / OpenAI / Ollama（OpenAI-Compatible Function Calling）** 在线大模型，同时内置确定性本地工具调度引擎供无 Key 离线体验与 100% 可复现自动化回归测试。

---

## 2. 目录结构

```text
StudyAgent/
├── app.py                              # Flask Web 工作台入口 (端口 5002)
├── cli.py                              # CLI 命令行交互入口
├── config.py                           # 环境配置与基准日期管理 (2026-11-06)
├── database.py                         # SQLite 持久化与工具审计日志
├── security.py                         # 提示词注入扫描与用户确认意图分类
├── tools/
│   ├── schemas.py                      # 4 项工具的 OpenAI Function Calling JSON Schema
│   ├── handlers.py                     # 真实 SQLite 工具函数与可控故障注入器
│   └── registry.py                     # 工具白名单、参数校验与写入确认安全网关
├── agent/
│   ├── prompts.py                      # 系统提示词与安全边界定义
│   ├── llm_client.py                   # DeepSeek/OpenAI 客户端 + 本地离线工具调度引擎
│   └── core.py                         # StudyAgent ReAct 循环与 Pending Confirmation 状态机
├── scripts/
│   ├── init_db.py                      # 数据库样本初始化/重置脚本 (附录 C.1)
│   └── run_evaluation.py               # 20 条标准评估自动化执行与报告生成脚本
├── data/materials/                     # 本地课程讲义资料库 (search_materials 数据源)
├── templates/ & static/                # 三栏可视化 Web 前端
├── tests/
│   ├── test_tools_unit.py              # 工具层、安全网关与 Web API 单元测试 (7 项)
│   └── test_eval_20.py                 # 附录 C.2 20 条标准评估 + 4.5 多步场景测试 (21 项)
├── docs/
│   ├── Agent总体设计与工具接口说明.md
│   ├── 评估测试报告与工具轨迹_20例.md
│   ├── 实验三实验报告_StudyAgent.md
│   └── 实验三答辩演示_StudyAgent.pptx
├── AI_DEV_LOG.md                       # AI 协作过程与人工决策记录 (附录 D.2)
├── requirements.txt                    # Python 依赖清单
├── .env.example                        # LLM 环境变量模板 (切勿提交真实 .env)
└── 启动系统.bat                         # Windows 一键启动脚本
```

---

## 3. 从零开始运行指南

### 步骤 1：准备环境与安装依赖
```powershell
cd d:\Agent\Antigravity\StudyAgent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 步骤 2：配置大模型 API（可选，支持在线与离线双模式）
复制 `.env.example` 为 `.env` 并填入您的密钥（若系统环境变量已设置 `DEEPSEEK_API_KEY`，程序将自动识别）：
```dotenv
STUDYAGENT_MODE=auto
DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
STUDYAGENT_BASE_DATE=2026-11-06
```
> 注：若暂未配置 API Key，将 `STUDYAGENT_MODE=offline`（或保持 `auto` 自动回退），依然可完整体验所有真实 SQLite 工具调用、多步计划与安全确认流程。

### 步骤 3：初始化附录 C.1 标准测试数据库
```powershell
python scripts/init_db.py --reset
```

### 步骤 4：启动系统
- **方式 A（推荐，Web 可视化工作台）**：
  ```powershell
  python app.py
  ```
  或直接双击根目录的 **`启动系统.bat`**，浏览器自动打开：**http://127.0.0.1:5002**
- **方式 B（CLI 命令行交互模式）**：
  ```powershell
  python cli.py
  ```

---

## 4. 自动化测试与 20 例标准评估复现命令

```powershell
# 1. 运行全量单元测试 + 附录 C.2 20 条评估 + 4.5 多步场景（共 28 项）
pytest -v

# 2. 运行 20 条标准评估并重新生成带工具轨迹的 Markdown 报告
python scripts/run_evaluation.py --mode offline

# 3. 附加执行在线真实 DeepSeek LLM 端到端抽样验证
python scripts/run_evaluation.py --mode offline --include-online-sample

# 4. 全量使用在线真实 DeepSeek LLM 跑完 20 条标准评估
python scripts/run_evaluation.py --mode llm
```

---

## 5. 交付文档导航

- 总体设计与工具 Schema：[docs/Agent总体设计与工具接口说明.md](docs/Agent总体设计与工具接口说明.md)
- 20 条评估测试报告与真实工具轨迹：[docs/评估测试报告与工具轨迹_20例.md](docs/评估测试报告与工具轨迹_20例.md)
- 实验三完整实验报告（含课程最终反思）：[docs/实验三实验报告_StudyAgent.md](docs/实验三实验报告_StudyAgent.md)
- 答辩演示 PPT：[docs/实验三答辩演示_StudyAgent.pptx](docs/实验三答辩演示_StudyAgent.pptx)
- AI 辅助开发过程日志：[AI_DEV_LOG.md](AI_DEV_LOG.md)
