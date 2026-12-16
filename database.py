"""
StudyAgent SQLite 数据持久化层
兼容实验一 StudyTask 的 tasks 表结构，并扩展：
- assignments：课程作业表（严格匹配附录 C.1 样本字段）
- tasks：用户待办任务表
- tool_logs：Agent 工具调用可观测审计日志表（P3-F08）
"""
import os
import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import DEFAULT_DB_PATH


def get_db_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(db_path: str = DEFAULT_DB_PATH) -> None:
    """创建数据库核心表结构"""
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)

    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()

        # 1. 课程作业表 (assignments)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course TEXT NOT NULL,
                title TEXT NOT NULL,
                due_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT '未完成',
                description TEXT DEFAULT '',
                estimated_hours REAL NOT NULL DEFAULT 2.0,
                created_at TEXT NOT NULL
            )
        """)

        # 2. 用户待办任务表 (tasks，兼容实验一 StudyTask 字段语义)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                course TEXT NOT NULL,
                description TEXT DEFAULT '',
                due_at TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT '中',
                status TEXT NOT NULL DEFAULT '待完成',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 3. 工具调用与 Agent 执行轨迹日志表 (tool_logs, P3-F08)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tool_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                arguments_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT DEFAULT '',
                duration_ms REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
        """)

        conn.commit()
    finally:
        conn.close()


def seed_default_data(db_path: str = DEFAULT_DB_PATH, force_reset: bool = False) -> None:
    """
    预置实验指导书附录 C.1 标准测试数据（测试基准日：2026-11-06）：
    - 数据结构 | 链表实验报告 | 2026-11-09 | 未完成
    - 数据库原理 | SQL 综合练习 | 2026-11-11 | 未完成
    - 软件工程 | 用例建模作业 | 2026-11-13 | 未完成
    - 操作系统 | 进程调度实验 | 2026-11-20 | 已提交
    同时预置代表性的用户待办任务（涵盖高/中/低优先级与待完成/进行中/已完成状态），
    用于验证附录 C.2 用例 05、06、07、14 等场景。
    """
    init_schema(db_path)
    now_str = "2026-11-06 09:00:00"
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()

        if force_reset:
            cursor.execute("DELETE FROM assignments")
            cursor.execute("DELETE FROM tasks")
            cursor.execute("DELETE FROM tool_logs")
            cursor.execute("DELETE FROM sqlite_sequence WHERE name IN ('assignments', 'tasks', 'tool_logs')")

        cursor.execute("SELECT COUNT(*) AS cnt FROM assignments")
        if cursor.fetchone()["cnt"] == 0:
            assignments = [
                (
                    "数据结构",
                    "链表实验报告",
                    "2026-11-09",
                    "未完成",
                    "实现带头结点的单链表增删改查及原地逆置算法，并提交实验报告与时间复杂度分析。",
                    2.5,
                    now_str,
                ),
                (
                    "数据库原理",
                    "SQL 综合练习",
                    "2026-11-11",
                    "未完成",
                    "完成多表连接、分组聚合、嵌套子查询与视图创建的 15 道 SQL 综合题。",
                    2.0,
                    now_str,
                ),
                (
                    "软件工程",
                    "用例建模作业",
                    "2026-11-13",
                    "未完成",
                    "绘制校园选课系统用例图并编写 3 个核心用例的详细规约文档。",
                    2.0,
                    now_str,
                ),
                (
                    "操作系统",
                    "进程调度实验",
                    "2026-11-20",
                    "已提交",
                    "实现时间片轮转（RR）与多级反馈队列（MLFQ）调度模拟器并提交性能对比图。",
                    3.0,
                    now_str,
                ),
            ]
            cursor.executemany(
                """
                INSERT INTO assignments (course, title, due_at, status, description, estimated_hours, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                assignments,
            )

        cursor.execute("SELECT COUNT(*) AS cnt FROM tasks")
        if cursor.fetchone()["cnt"] == 0:
            tasks = [
                (
                    "复习数据结构链表指针操作",
                    "数据结构",
                    "整理单链表插入、删除边界条件，准备链表实验",
                    "2026-11-08",
                    "高",
                    "进行中",
                    now_str,
                    now_str,
                ),
                (
                    "整理数据库第三范式笔记",
                    "数据库原理",
                    "梳理函数依赖与 BCNF 分解例题",
                    "2026-11-10",
                    "中",
                    "待完成",
                    now_str,
                    now_str,
                ),
                (
                    "完成操作系统进程调度实验提交",
                    "操作系统",
                    "已在课程平台上传源码与实验报告",
                    "2026-11-05",
                    "高",
                    "已完成",
                    now_str,
                    now_str,
                ),
                (
                    "阅读软件工程设计模式参考章节",
                    "软件工程",
                    "预习策略模式与观察者模式案例",
                    "2026-11-12",
                    "低",
                    "待完成",
                    now_str,
                    now_str,
                ),
            ]
            cursor.executemany(
                """
                INSERT INTO tasks (title, course, description, due_at, priority, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                tasks,
            )

        conn.commit()
    finally:
        conn.close()


def ensure_db_ready(db_path: str = DEFAULT_DB_PATH) -> None:
    """确保数据库已初始化并包含初始演示数据"""
    init_schema(db_path)
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS cnt FROM assignments")
        a_cnt = cursor.fetchone()["cnt"]
    finally:
        conn.close()
    if a_cnt == 0:
        seed_default_data(db_path, force_reset=False)


def record_tool_log(
    session_id: str,
    turn_id: str,
    tool_name: str,
    arguments: Dict[str, Any],
    result: Dict[str, Any],
    status: str,
    duration_ms: float,
    error_message: str = "",
    db_path: str = DEFAULT_DB_PATH,
) -> int:
    """将每一次工具调用的输入、输出、状态、耗时持久化写入 tool_logs（P3-F08）"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO tool_logs (
                session_id, turn_id, tool_name, arguments_json,
                result_json, status, error_message, duration_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                turn_id,
                tool_name,
                json.dumps(arguments, ensure_ascii=False),
                json.dumps(result, ensure_ascii=False),
                status,
                error_message or "",
                round(duration_ms, 2),
                now_str,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)
    finally:
        conn.close()


def get_recent_tool_logs(
    limit: int = 50,
    session_id: Optional[str] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """查询工具执行日志，用于前端可观测面板与评估审计"""
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        if session_id:
            cursor.execute(
                "SELECT * FROM tool_logs WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            )
        else:
            cursor.execute(
                "SELECT * FROM tool_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        rows = cursor.fetchall()
        logs = []
        for r in rows:
            item = dict(r)
            try:
                item["arguments"] = json.loads(item["arguments_json"])
            except Exception:
                item["arguments"] = {}
            try:
                item["result"] = json.loads(item["result_json"])
            except Exception:
                item["result"] = {}
            logs.append(item)
        return logs
    finally:
        conn.close()


def get_all_assignments(db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM assignments ORDER BY due_at ASC, id ASC")
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def get_all_tasks(db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM tasks ORDER BY due_at ASC, id ASC")
        return [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()
