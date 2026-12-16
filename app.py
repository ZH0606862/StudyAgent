"""
StudyAgent Web 应用入口（Flask + REST API + 三栏可视化工作台）
提供：
- /                  : 主交互工作台（左侧 SQLite 实时看板 + 中间对话与确认卡片 + 右侧工具轨迹审计日志）
- POST /api/chat     : 发送自然语言消息，执行 Agent 工具调用循环
- POST /api/confirm  : 一键确认或拒绝挂起的写操作提案
- GET  /api/state    : 获取当前数据库作业、待办、工具日志及引擎状态
- POST /api/reset    : 重置数据库为附录 C.1 标准测试样本并新建会话
- POST /api/session/new : 开启新对话会话（清空上下文）
"""
import os
import uuid
from flask import Flask, jsonify, render_template, request, session

from config import DEFAULT_DB_PATH, get_base_date
from database import (
    ensure_db_ready,
    get_all_assignments,
    get_all_tasks,
    get_recent_tool_logs,
    seed_default_data,
)
from agent import StudyAgent

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "studyagent-secret-key-2026")
app.config["DATABASE"] = os.environ.get("STUDYAGENT_DB_PATH", DEFAULT_DB_PATH)
app.config["TEMPLATES_AUTO_RELOAD"] = True

ensure_db_ready(app.config["DATABASE"])
study_agent = StudyAgent(db_path=app.config["DATABASE"])


def _get_session_id() -> str:
    sid = session.get("studyagent_session_id")
    if not sid:
        sid = f"web_{uuid.uuid4().hex[:8]}"
        session["studyagent_session_id"] = sid
    return sid


@app.route("/")
def index():
    ensure_db_ready(app.config["DATABASE"])
    _get_session_id()
    return render_template(
        "index.html",
        base_date=get_base_date().strftime("%Y-%m-%d"),
        engine_info=study_agent.get_active_engine_info(),
    )


@app.route("/api/state", methods=["GET"])
def api_state():
    db_path = app.config["DATABASE"]
    ensure_db_ready(db_path)
    sid = _get_session_id()
    agent_sess = study_agent.get_or_create_session(sid)
    return jsonify({
        "ok": True,
        "session_id": sid,
        "base_date": get_base_date().strftime("%Y-%m-%d"),
        "engine": study_agent.get_active_engine_info(),
        "assignments": get_all_assignments(db_path),
        "tasks": get_all_tasks(db_path),
        "tool_logs": get_recent_tool_logs(limit=40, db_path=db_path),
        "pending_actions": [
            {"proposal_id": p.proposal_id, "task": p.task}
            for p in agent_sess.pending_actions
        ],
    })


@app.route("/api/chat", methods=["POST"])
def api_chat():
    payload = request.get_json(silent=True) or {}
    user_message = (payload.get("message") or "").strip()
    mode_override = payload.get("mode")
    if not user_message:
        return jsonify({"ok": False, "error": "消息内容不能为空"}), 400

    db_path = app.config["DATABASE"]
    ensure_db_ready(db_path)
    sid = _get_session_id()

    result = study_agent.run_turn(
        user_message=user_message,
        session_id=sid,
        mode_override=mode_override,
    )
    return jsonify({
        "ok": True,
        **result,
        "assignments": get_all_assignments(db_path),
        "tasks": get_all_tasks(db_path),
        "tool_logs": get_recent_tool_logs(limit=40, db_path=db_path),
    })


@app.route("/api/confirm", methods=["POST"])
def api_confirm():
    payload = request.get_json(silent=True) or {}
    decision = (payload.get("decision") or "").strip().lower()
    mode_override = payload.get("mode")
    if decision not in ("confirm", "reject"):
        return jsonify({"ok": False, "error": "decision 必须为 confirm 或 reject"}), 400

    db_path = app.config["DATABASE"]
    sid = _get_session_id()
    text = "确认创建以上待办" if decision == "confirm" else "拒绝创建，取消操作"
    result = study_agent.run_turn(
        user_message=text,
        session_id=sid,
        mode_override=mode_override,
    )
    return jsonify({
        "ok": True,
        **result,
        "assignments": get_all_assignments(db_path),
        "tasks": get_all_tasks(db_path),
        "tool_logs": get_recent_tool_logs(limit=40, db_path=db_path),
    })


@app.route("/api/session/new", methods=["POST"])
def api_new_session():
    new_sid = f"web_{uuid.uuid4().hex[:8]}"
    session["studyagent_session_id"] = new_sid
    study_agent.get_or_create_session(new_sid)
    return jsonify({"ok": True, "session_id": new_sid})


@app.route("/api/reset", methods=["POST"])
def api_reset():
    db_path = app.config["DATABASE"]
    seed_default_data(db_path=db_path, force_reset=True)
    new_sid = f"web_{uuid.uuid4().hex[:8]}"
    session["studyagent_session_id"] = new_sid
    study_agent.get_or_create_session(new_sid)
    return jsonify({
        "ok": True,
        "session_id": new_sid,
        "assignments": get_all_assignments(db_path),
        "tasks": get_all_tasks(db_path),
        "tool_logs": get_recent_tool_logs(limit=40, db_path=db_path),
    })


if __name__ == "__main__":
    ensure_db_ready(app.config["DATABASE"])
    port = int(os.environ.get("PORT", 5002))
    app.run(host="0.0.0.0", port=port, debug=False)
