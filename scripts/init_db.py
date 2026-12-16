"""
数据库初始化与标准测试样本重置脚本
使用方式：
    python scripts/init_db.py           # 初始化数据库（若为空则写入附录 C.1 样本）
    python scripts/init_db.py --reset   # 清空并强制重置为附录 C.1 标准样本
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DEFAULT_DB_PATH
from database import seed_default_data, get_all_assignments, get_all_tasks


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化 StudyAgent SQLite 数据库")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="数据库文件路径")
    parser.add_argument("--reset", action="store_true", help="强制重置为附录 C.1 初始测试样本")
    args = parser.parse_args()

    seed_default_data(db_path=args.db, force_reset=args.reset)
    assignments = get_all_assignments(args.db)
    tasks = get_all_tasks(args.db)
    print(f"[OK] 数据库初始化完成：{args.db}")
    print(f"     - 预置课程作业数：{len(assignments)}")
    for a in assignments:
        print(f"       #{a['id']} [{a['course']}] {a['title']} (截止: {a['due_at']}, 状态: {a['status']})")
    print(f"     - 预置待办任务数：{len(tasks)}")
    for t in tasks:
        print(f"       #{t['id']} [{t['course']}] {t['title']} (截止: {t['due_at']}, 优先级: {t['priority']}, 状态: {t['status']})")


if __name__ == "__main__":
    main()
