"""
StudyAgent 工具接口 JSON Schema 定义（遵循 OpenAI Tool Calling 标准）
对应实验指导书 4.3 节：
- 必做 3 项：get_assignments, get_tasks, create_task
- 选做 1 项：search_materials
"""
from typing import Any, Dict, List

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_assignments",
            "description": (
                "查询 SQLite 数据库中的课程作业记录及截止日期。支持按课程名称、截止日期区间和完成状态筛选。"
                "返回结构化 JSON，所有关于作业和截止日期的事实必须以此工具返回为准，严禁编造。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "course": {
                        "type": "string",
                        "description": "可选，课程名称（支持模糊或精确匹配，例如 '数据结构'、'软件工程'）",
                    },
                    "due_before": {
                        "type": "string",
                        "description": "可选，截止日期上限（包含当天），格式必须为 YYYY-MM-DD",
                    },
                    "due_after": {
                        "type": "string",
                        "description": "可选，截止日期下限（包含当天），格式必须为 YYYY-MM-DD",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["未完成", "已提交"],
                        "description": "可选，作业提交状态：'未完成' 或 '已提交'",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_tasks",
            "description": (
                "读取 SQLite 数据库中用户已有的待办任务及完成情况。支持按任务状态、所属课程、优先级筛选。"
                "可用于查看现有待办、避免重复建议或重复创建。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["待完成", "进行中", "已完成"],
                        "description": "可选，任务状态：'待完成'、'进行中' 或 '已完成'",
                    },
                    "course": {
                        "type": "string",
                        "description": "可选，所属课程名称",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["高", "中", "低"],
                        "description": "可选，任务优先级：'高'、'中' 或 '低'",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": (
                "向 SQLite 数据库创建一条新的学习待办任务（写操作，受安全确认门控保护）。"
                "必须提供合法的 title、course、due_at（YYYY-MM-DD）及 priority（高/中/低）。"
                "注意：当用户尚未明确确认时，系统网关会自动拦截写入并返回待确认提案，需先向用户征求确认。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "必填，待办任务标题（1~100 字）",
                    },
                    "course": {
                        "type": "string",
                        "description": "必填，所属课程名称（1~60 字）",
                    },
                    "due_at": {
                        "type": "string",
                        "description": "必填，截止日期，严格格式 YYYY-MM-DD（必须是真实存在的日历日期）",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["高", "中", "低"],
                        "description": "可选，任务优先级，默认为 '中'",
                    },
                    "description": {
                        "type": "string",
                        "description": "可选，任务详细说明",
                    },
                },
                "required": ["title", "course", "due_at"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_materials",
            "description": (
                "（选做工具）在本地课程资料库中按关键词检索讲义与实验指导内容，并返回匹配的文件名、章节标题与原文摘录。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "必填，检索关键词（例如 '链表'、'SQL'、'用例图'）",
                    },
                },
                "required": ["query"],
            },
        },
    },
]

WRITE_TOOLS = {"create_task"}
READ_ONLY_TOOLS = {"get_assignments", "get_tasks", "search_materials"}
ALL_TOOL_NAMES = WRITE_TOOLS | READ_ONLY_TOOLS
