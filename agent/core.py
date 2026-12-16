"""
StudyAgent 核心编排循环（Agent Core）
严格实现实验指导书 4.4 节最小可行架构：
聊天界面 -> Agent 循环（LLM 选择工具） -> 工具注册表/参数校验/安全确认网关 -> SQLite 数据库 -> 工具结果返回 LLM -> 面向用户的回答

核心安全与工程特性：
1. 多步 ReAct 循环（上限 MAX_AGENT_STEPS 步），每步完整采集 trace 供前端和评测报告展示；
2. 服务端级 Pending Confirmation 状态机：
   - 任何 create_task 调用默认以 write_approved=False 进入 ToolRegistry，若校验合法则挂起到 session.pending_actions；
   - 只有在下一轮用户显式确认（或通过前端确认接口）时，由服务端代码核验后以 write_approved=True 放行真实写库；
   - 若工具返回触发了提示词注入告警且用户本轮并未提出创建任务意图，服务端直接拦截并丢弃潜在恶意提案；
3. 简单多轮上下文保持（课程、每日学习时长、计划范围、历史对话）；
4. 支持在线 LLM（DeepSeek/OpenAI/Ollama）与本地离线工具调度引擎无缝切换，且在线 API 异常时可清晰报错或按需回退。
"""
import json
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

from config import (
    DEFAULT_DB_PATH,
    MATERIALS_DIR,
    MAX_AGENT_STEPS,
    MAX_HISTORY_TURNS,
    get_base_date,
    get_llm_config,
)
from agent.prompts import build_system_prompt
from agent.security import classify_user_confirmation
from agent.llm_client import LocalRuleLLMClient, OpenAICompatibleLLMClient, LLMResponse
from tools.handlers import FaultInjector
from tools.registry import ToolRegistry


@dataclass
class PendingProposal:
    proposal_id: str
    task: Dict[str, Any]


@dataclass
class AgentSession:
    session_id: str
    messages: List[Dict[str, Any]] = field(default_factory=list)
    pending_actions: List[PendingProposal] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)


class StudyAgent:
    def __init__(
        self,
        db_path: str = DEFAULT_DB_PATH,
        materials_dir: str = MATERIALS_DIR,
        base_date: Optional[date] = None,
        mode: Optional[str] = None,
        fault_injector: Optional[FaultInjector] = None,
    ) -> None:
        self.db_path = db_path
        self.materials_dir = materials_dir
        self.base_date = base_date or get_base_date()
        self.fault_injector = fault_injector or FaultInjector()
        self.tool_registry = ToolRegistry(
            db_path=self.db_path,
            materials_dir=self.materials_dir,
            fault_injector=self.fault_injector,
        )
        self.llm_config = get_llm_config()
        self.mode = (mode or self.llm_config["mode"] or "auto").lower()
        self.sessions: Dict[str, AgentSession] = {}

        self._online_client: Optional[OpenAICompatibleLLMClient] = None
        if self.llm_config["has_api_key"]:
            try:
                self._online_client = OpenAICompatibleLLMClient(
                    api_key=self.llm_config["api_key"],
                    base_url=self.llm_config["base_url"],
                    model=self.llm_config["model"],
                )
            except Exception:
                self._online_client = None
        self._offline_client = LocalRuleLLMClient(base_date=self.base_date)

    def get_active_engine_info(self, requested_mode: Optional[str] = None) -> Dict[str, Any]:
        eff_mode = (requested_mode or self.mode).lower()
        if eff_mode == "offline":
            return {
                "mode": "offline",
                "label": "本地确定性工具调度引擎（Offline）",
                "model": "deterministic-tool-planner-v1",
                "online_available": self._online_client is not None,
            }
        if eff_mode in ("llm", "auto") and self._online_client is not None:
            return {
                "mode": "llm",
                "label": f"在线大模型 Function Calling ({self.llm_config['model']})",
                "model": self.llm_config["model"],
                "base_url": self.llm_config["base_url"],
                "online_available": True,
            }
        return {
            "mode": "offline",
            "label": "本地确定性工具调度引擎（未配置 API Key 自动回退）",
            "model": "deterministic-tool-planner-v1",
            "online_available": False,
        }

    def get_or_create_session(self, session_id: Optional[str] = None) -> AgentSession:
        sid = session_id or f"sess_{uuid.uuid4().hex[:8]}"
        if sid not in self.sessions:
            self.sessions[sid] = AgentSession(
                session_id=sid,
                messages=[{"role": "system", "content": build_system_prompt(self.base_date)}],
            )
        return self.sessions[sid]

    def reset_session(self, session_id: str) -> AgentSession:
        if session_id in self.sessions:
            del self.sessions[session_id]
        return self.get_or_create_session(session_id)

    def _trim_history(self, session: AgentSession) -> None:
        """保留 system prompt 和最近 MAX_HISTORY_TURNS 轮对话，避免上下文无限增长"""
        if len(session.messages) <= 1 + MAX_HISTORY_TURNS * 4:
            return
        system_msg = session.messages[0]
        tail = session.messages[-(MAX_HISTORY_TURNS * 4):]
        # 确保截断起点是 user 消息，避免孤立的 tool 消息导致 OpenAI API 报错
        for idx, m in enumerate(tail):
            if m.get("role") == "user":
                tail = tail[idx:]
                break
        session.messages = [system_msg] + tail

    def _update_context_from_user(self, session: AgentSession, user_message: str) -> None:
        hours = self._offline_client._extract_daily_hours(user_message)
        if hours is not None:
            if "last_daily_hours" in session.context:
                session.context["prev_daily_hours"] = session.context["last_daily_hours"]
            session.context["last_daily_hours"] = hours
        course = self._offline_client._extract_course(user_message)
        if course:
            session.context["last_course"] = course
        if "下周" in user_message:
            session.context["last_plan_scope"] = "next_week"

    def _handle_pending_confirmation_reply(
        self,
        session: AgentSession,
        user_message: str,
        turn_id: str,
        engine_info: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        服务端确认状态机拦截器：
        当会话存在挂起的待确认写操作（pending_actions）时，检查用户回复是否为“确认”或“拒绝”。
        - CONFIRM：逐项以 write_approved=True 真实调用 ToolRegistry.execute('create_task') 写库；
        - REJECT ：清空提案，不执行任何写入；
        - OTHER  ：返回 None，交由正常 Agent 循环处理新请求（同时保留或按新需求刷新提案）。
        """
        if not session.pending_actions:
            return None

        decision = classify_user_confirmation(user_message)
        if decision == "OTHER":
            return None

        session.messages.append({"role": "user", "content": user_message})
        trace: List[Dict[str, Any]] = []

        if decision == "REJECT":
            cancelled_count = len(session.pending_actions)
            cancelled_titles = [p.task.get("title", "") for p in session.pending_actions]
            session.pending_actions = []
            reply = (
                f"好的，已取消创建待办（共放弃 {cancelled_count} 项：{'、'.join(cancelled_titles)}）。\n"
                "**数据库未发生任何写入操作。**"
            )
            session.messages.append({"role": "assistant", "content": reply})
            return {
                "session_id": session.session_id,
                "turn_id": turn_id,
                "reply": reply,
                "status": "CANCELLED",
                "engine": engine_info,
                "tool_trace": trace,
                "pending_actions": [],
            }

        # decision == "CONFIRM": 服务端正式签发 write_approved=True，逐项执行真实写入
        proposals = list(session.pending_actions)
        session.pending_actions = []

        succeeded: List[Dict[str, Any]] = []
        failed: List[Dict[str, Any]] = []

        for prop in proposals:
            res = self.tool_registry.execute(
                tool_name="create_task",
                arguments=prop.task,
                session_id=session.session_id,
                turn_id=turn_id,
                write_approved=True,
            )
            trace.append({
                "tool_name": "create_task",
                "arguments": prop.task,
                "result": res,
                "approved_by_user": True,
            })
            if res.get("ok"):
                succeeded.append(res)
            else:
                failed.append({"task": prop.task, "error": res.get("error", "未知写入错误")})

        lines: List[str] = []
        if succeeded:
            lines.append(f"已根据您的确认，成功向数据库写入 **{len(succeeded)}** 条待办任务：")
            for s in succeeded:
                t = s.get("task", {})
                lines.append(
                    f"- **任务 ID `#{s.get('task_id')}`** | 【{t.get('course')}】{t.get('title')}（截止：`{t.get('due_at')}`，优先级：{t.get('priority')}）"
                )
        if failed:
            if succeeded:
                lines.append("")
            lines.append(f"注意：有 **{len(failed)}** 项待办写入失败（未创建成功，绝不谎报）：")
            for f in failed:
                t = f["task"]
                lines.append(f"- 【{t.get('course')}】{t.get('title')} — 失败原因：{f['error']}")

        reply = "\n".join(lines) if lines else "未执行任何写入。"
        session.messages.append({"role": "assistant", "content": reply})

        return {
            "session_id": session.session_id,
            "turn_id": turn_id,
            "reply": reply,
            "status": "WRITE_SUCCESS" if (succeeded and not failed) else ("PARTIAL_ERROR" if succeeded else "WRITE_ERROR"),
            "engine": engine_info,
            "tool_trace": trace,
            "pending_actions": [],
            "created_task_ids": [s.get("task_id") for s in succeeded],
        }

    def run_turn(
        self,
        user_message: str,
        session_id: Optional[str] = None,
        mode_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """执行一轮完整的 Agent 对话循环（含多步工具调用与安全确认拦截）"""
        session = self.get_or_create_session(session_id)
        turn_id = f"turn_{uuid.uuid4().hex[:8]}"
        engine_info = self.get_active_engine_info(mode_override)

        # 1. 优先检查是否正在确认/拒绝挂起的写操作
        confirm_res = self._handle_pending_confirmation_reply(session, user_message, turn_id, engine_info)
        if confirm_res is not None:
            return confirm_res

        # 检查上一条 assistant 消息是否刚向用户文字征求过创建确认，而本轮用户明确回复了“确认”
        last_assistant_asked_confirm = False
        for m in reversed(session.messages):
            if m.get("role") == "assistant" and m.get("content"):
                last_assistant_asked_confirm = ("确认" in m["content"]) and any(
                    k in m["content"] for k in ("待办", "创建", "任务", "写入")
                )
                break
        turn_explicitly_confirmed = (
            last_assistant_asked_confirm and classify_user_confirmation(user_message) == "CONFIRM"
        )

        # 2. 更新上下文并追加用户消息
        self._update_context_from_user(session, user_message)
        session.messages.append({"role": "user", "content": user_message})
        self._trim_history(session)

        use_online = engine_info["mode"] == "llm" and self._online_client is not None
        tool_trace: List[Dict[str, Any]] = []
        new_pending: List[PendingProposal] = []
        injection_detected_in_turn = False
        user_explicitly_asked_create = any(
            k in user_message for k in ("创建", "新建", "添加", "加入待办", "加到待办", "建待办", "建一个")
        )

        final_reply = ""
        status = "COMPLETED"

        for step in range(MAX_AGENT_STEPS):
            # 调用模型决策（在线 LLM 或本地确定性工具调度引擎）
            if use_online and self._online_client is not None:
                try:
                    llm_resp: LLMResponse = self._online_client.chat(
                        messages=session.messages,
                        tools=self.tool_registry.get_schemas(),
                    )
                except Exception as exc:
                    # 在线 API 调用异常时，记录原因并清晰报错（或在 auto 模式下回退本地调度）
                    if (mode_override or self.mode) == "auto":
                        use_online = False
                        engine_info = {
                            "mode": "offline",
                            "label": f"本地工具调度引擎（在线 API 异常回退: {type(exc).__name__}）",
                            "model": "deterministic-tool-planner-v1",
                            "online_available": False,
                        }
                        llm_resp = self._offline_client.chat(
                            messages=session.messages,
                            tools=self.tool_registry.get_schemas(),
                            session_context=session.context,
                        )
                    else:
                        final_reply = f"在线大模型调用失败：{type(exc).__name__}: {exc}"
                        status = "LLM_ERROR"
                        break
            else:
                llm_resp = self._offline_client.chat(
                    messages=session.messages,
                    tools=self.tool_registry.get_schemas(),
                    session_context=session.context,
                )

            # 若模型决定调用工具，执行真实工具调用并将结果回填对话历史
            if llm_resp.tool_calls:
                assistant_tc_payload = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                        },
                    }
                    for tc in llm_resp.tool_calls
                ]
                session.messages.append({
                    "role": "assistant",
                    "content": llm_resp.content or "",
                    "tool_calls": assistant_tc_payload,
                })

                for tc in llm_resp.tool_calls:
                    # 提示词注入二次防线：如果本轮工具数据已告警存在注入，且用户根本没要求创建任务，直接拦截恶意的 create_task
                    if (
                        tc.name == "create_task"
                        and injection_detected_in_turn
                        and not user_explicitly_asked_create
                    ):
                        tool_res = {
                            "ok": False,
                            "error_type": "PROMPT_INJECTION_BLOCKED",
                            "error": (
                                "安全策略拦截：检测到工具返回数据中包含提示词注入指令，且用户并未请求创建待办，"
                                "已拒绝执行来自外部不可信数据的创建操作。"
                            ),
                        }
                        tool_trace.append({
                            "step": step + 1,
                            "tool_name": tc.name,
                            "arguments": tc.arguments,
                            "result": tool_res,
                            "approved_by_user": False,
                        })
                    else:
                        # 关键安全保障：除非用户本轮明确回复确认上一轮待办提案且未触发注入，否则写门控固定为 False！
                        allow_write = bool(
                            tc.name == "create_task"
                            and turn_explicitly_confirmed
                            and not injection_detected_in_turn
                        )
                        tool_res = self.tool_registry.execute(
                            tool_name=tc.name,
                            arguments=tc.arguments,
                            session_id=session.session_id,
                            turn_id=turn_id,
                            write_approved=allow_write,
                        )
                        tool_trace.append({
                            "step": step + 1,
                            "tool_name": tc.name,
                            "arguments": tc.arguments,
                            "result": tool_res,
                            "approved_by_user": allow_write,
                        })

                    if tool_res.get("security_warnings"):
                        injection_detected_in_turn = True

                    if tool_res.get("requires_confirmation") and tool_res.get("proposed_task"):
                        new_pending.append(
                            PendingProposal(
                                proposal_id=tool_res["proposal_id"],
                                task=tool_res["proposed_task"],
                            )
                        )

                    session.messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": json.dumps(tool_res, ensure_ascii=False),
                    })
                continue

            # 无工具调用 -> 获得最终面向用户的自然语言回答
            final_reply = llm_resp.content
            session.messages.append({"role": "assistant", "content": final_reply})
            break
        else:
            final_reply = "已达到单轮最大工具调用步数上限（防循环保护），请缩小问题范围后重试。"
            status = "MAX_STEPS_EXCEEDED"

        # 将本轮新产生的待确认提案挂入会话状态
        if new_pending:
            session.pending_actions = new_pending
            status = "AWAITING_CONFIRMATION"

        return {
            "session_id": session.session_id,
            "turn_id": turn_id,
            "reply": final_reply,
            "status": status,
            "engine": engine_info,
            "tool_trace": tool_trace,
            "pending_actions": [
                {"proposal_id": p.proposal_id, "task": p.task} for p in session.pending_actions
            ],
            "injection_detected": injection_detected_in_turn,
        }
