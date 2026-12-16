"""
StudyAgent 命令行交互入口（CLI）
使用方式：
    python cli.py                 # 自动模式（有 API Key 走在线 LLM，无 Key 走离线调度）
    python cli.py --mode offline  # 强制离线确定性工具调度模式
    python cli.py --mode llm      # 强制在线 LLM Function Calling 模式
"""
import argparse
import json
from config import DEFAULT_DB_PATH, get_base_date
from database import ensure_db_ready
from agent import StudyAgent


def main() -> None:
    parser = argparse.ArgumentParser(description="StudyAgent 命令行交互助理")
    parser.add_argument("--mode", choices=["auto", "llm", "offline"], default="auto", help="运行引擎模式")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite 数据库路径")
    args = parser.parse_args()

    ensure_db_ready(args.db)
    agent = StudyAgent(db_path=args.db, mode=args.mode)
    session = agent.get_or_create_session()
    engine = agent.get_active_engine_info()

    print("=" * 68)
    print("  StudyAgent 智能学习助理（实验三 - 单 Agent + 真实工具调用）")
    print(f"  当前引擎：{engine['label']}")
    print(f"  测试基准日：{get_base_date().strftime('%Y-%m-%d')}  |  数据库：{args.db}")
    print("  输入 /new 开启新会话，输入 /exit 或 quit 退出")
    print("=" * 68)

    while True:
        try:
            user_input = input("\n你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已退出 StudyAgent。")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "/exit"):
            print("再见！")
            break
        if user_input == "/new":
            session = agent.reset_session(session.session_id)
            print("[系统] 已开启新会话并清空上下文。")
            continue

        res = agent.run_turn(user_input, session_id=session.session_id)
        if res["tool_trace"]:
            print("\n  [工具调用轨迹]")
            for idx, step in enumerate(res["tool_trace"], 1):
                ok_flag = step["result"].get("ok")
                req_conf = step["result"].get("requires_confirmation")
                tag = "待确认拦截" if req_conf else ("成功" if ok_flag else "拦截/错误")
                print(
                    f"    {idx}. {step['tool_name']}({json.dumps(step['arguments'], ensure_ascii=False)}) -> [{tag}]"
                )
        print(f"\nStudyAgent [{res['status']}] >\n{res['reply']}")


if __name__ == "__main__":
    main()
