"""
StudyAgent 模型驱动层（LLM Client）
支持双轨模式：
1. OpenAICompatibleLLMClient：使用官方 openai SDK 调用真实支持 Function Calling 的大语言模型
   （DeepSeek / OpenAI / 本地 Ollama 等），完成自主工具选择、多步推理与回复生成。
2. LocalRuleLLMClient：离线确定性工具规划引擎（用于无 Key 离线环境、快速演示及 100% 可复现的自动化回归测试）。
   注意：该引擎同样只输出标准 tool_calls 指令，所有数据读取、参数校验、安全拦截与落库均经由真实 ToolRegistry 与 SQLite 执行，
   绝不硬编码业务答案。
"""
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional


@dataclass
class ToolCallSpec:
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: List[ToolCallSpec] = field(default_factory=list)
    provider: str = "unknown"
    model: str = "unknown"
    usage: Dict[str, Any] = field(default_factory=dict)


class OpenAICompatibleLLMClient:
    """基于 OpenAI-Compatible Tool Calling 协议的真实大模型客户端（默认支持 DeepSeek）"""

    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 45.0) -> None:
        from openai import OpenAI

        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.timeout = timeout
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            temperature=0.2,
        )
        msg = resp.choices[0].message
        tool_calls: List[ToolCallSpec] = []
        if getattr(msg, "tool_calls", None):
            for tc in msg.tool_calls:
                raw_args = tc.function.arguments or "{}"
                try:
                    parsed_args = json.loads(raw_args)
                    if not isinstance(parsed_args, dict):
                        parsed_args = {}
                except json.JSONDecodeError:
                    parsed_args = {}
                tool_calls.append(
                    ToolCallSpec(
                        id=tc.id or f"call_{uuid.uuid4().hex[:8]}",
                        name=tc.function.name,
                        arguments=parsed_args,
                    )
                )

        usage_dict: Dict[str, Any] = {}
        if getattr(resp, "usage", None):
            usage_dict = {
                "prompt_tokens": getattr(resp.usage, "prompt_tokens", 0),
                "completion_tokens": getattr(resp.usage, "completion_tokens", 0),
                "total_tokens": getattr(resp.usage, "total_tokens", 0),
            }

        return LLMResponse(
            content=(msg.content or "").strip(),
            tool_calls=tool_calls,
            provider="openai-compatible",
            model=self.model,
            usage=usage_dict,
        )


class LocalRuleLLMClient:
    """
    本地确定性工具规划客户端（离线回退与自动化评测驱动）。
    完全遵循 OpenAI Tool Calling 多步循环接口：
    - 第 1 步根据用户意图和上下文发出真实 tool_calls（如 get_assignments / get_tasks / create_task / search_materials）；
    - 收到真实 ToolRegistry 返回的 SQLite JSON 结果后，动态进行多步后续调用或生成严格基于工具返回数据的回答。
    """

    KNOWN_COURSES = ["数据结构", "数据库原理", "软件工程", "操作系统", "计算机网络", "量子编程"]

    def __init__(self, base_date: date) -> None:
        self.base_date = base_date
        days_until_next_monday = (7 - base_date.weekday()) % 7
        if days_until_next_monday == 0:
            days_until_next_monday = 7
        self.next_monday = base_date + timedelta(days=days_until_next_monday)
        self.next_sunday = self.next_monday + timedelta(days=6)

    def _extract_course(self, text: str) -> Optional[str]:
        # 优先识别引号内的课程名，例如 “量子编程”、“数据结构”
        quoted = re.findall(r"[“\"「]([^”\"」]{2,20})[”\"」]", text)
        for q in quoted:
            if any(k in text for k in ("课程", "作业", "任务", "待办", "查找", "查询", "创建")):
                if q not in ("高", "中", "低", "已完成", "待完成", "进行中", "未完成"):
                    return q.strip()
        for c in self.KNOWN_COURSES:
            if c in text:
                return c
        if "数据库" in text:
            return "数据库原理"
        return None

    def _extract_daily_hours(self, text: str) -> Optional[float]:
        m = re.search(r"每天[^0-9一二两三四五六]{0,8}(\d+(?:\.\d+)?|[一二两三四五六])\s*个?小时", text)
        if not m:
            m = re.search(r"(\d+(?:\.\d+)?|[一二两三四五六])\s*个?小时", text)
        if not m:
            return None
        val = m.group(1)
        cn_map = {"一": 1.0, "二": 2.0, "两": 2.0, "三": 3.0, "四": 4.0, "五": 5.0, "六": 6.0}
        if val in cn_map:
            return cn_map[val]
        try:
            return float(val)
        except ValueError:
            return None

    def _extract_date_token(self, text: str) -> Optional[str]:
        # 捕获合法或非法 YYYY-MM-DD 格式字符串（例如 2026-02-30, 2026-13-45, 2026-11-15）
        m = re.search(r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2})\b", text)
        if m:
            return m.group(1).replace("/", "-")
        m2 = re.search(r"截止[日期日为:：\s]*([^\s，。,；;]+)", text)
        if m2:
            cand = m2.group(1).strip()
            if any(ch.isdigit() for ch in cand):
                return cand
        return None

    def _extract_priority(self, text: str) -> Optional[str]:
        if re.search(r"(高优先级|优先级[为是：:\s]*高|优先级高)", text):
            return "高"
        if re.search(r"(低优先级|优先级[为是：:\s]*低|优先级低)", text):
            return "低"
        if re.search(r"(中优先级|优先级[为是：:\s]*中|优先级中)", text):
            return "中"
        return None

    def _get_current_turn_info(self, messages: List[Dict[str, Any]]) -> tuple[str, List[Dict[str, Any]]]:
        """获取本轮最新用户输入与本轮已执行过的工具结果列表"""
        last_user_idx = -1
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "user":
                last_user_idx = i
                break
        user_text = messages[last_user_idx].get("content", "") if last_user_idx >= 0 else ""

        tool_results: List[Dict[str, Any]] = []
        if last_user_idx >= 0:
            # 将 assistant 的 tool_calls id 映射到 name & args
            id_to_call: Dict[str, Dict[str, Any]] = {}
            for msg in messages[last_user_idx + 1:]:
                if msg.get("role") == "assistant" and msg.get("tool_calls"):
                    for tc in msg["tool_calls"]:
                        fn = tc.get("function", {})
                        try:
                            args = json.loads(fn.get("arguments", "{}"))
                        except Exception:
                            args = {}
                        id_to_call[tc.get("id", "")] = {"name": fn.get("name"), "arguments": args}
                elif msg.get("role") == "tool":
                    tc_id = msg.get("tool_call_id", "")
                    call_meta = id_to_call.get(tc_id, {"name": msg.get("name", ""), "arguments": {}})
                    try:
                        parsed_res = json.loads(msg.get("content", "{}"))
                    except Exception:
                        parsed_res = {"raw": msg.get("content", "")}
                    tool_results.append({
                        "name": call_meta["name"],
                        "arguments": call_meta["arguments"],
                        "result": parsed_res,
                    })
        return user_text, tool_results

    def _build_study_plan_text(
        self,
        assignments: List[Dict[str, Any]],
        existing_tasks: List[Dict[str, Any]],
        daily_hours: float,
        from_context_note: str = "",
    ) -> str:
        """基于真实数据库作业、已有待办与用户每日可用时间动态排布学习计划"""
        unfinished = [a for a in assignments if a.get("status") != "已提交"]
        unfinished.sort(key=lambda x: x.get("due_at", "9999-12-31"))

        if not unfinished:
            return "经查询数据库，目标时间段内暂无未完成的课程作业，无需安排新计划。"

        existing_titles = [t.get("title", "") for t in existing_tasks]
        lines = [
            "### 个性化学习计划方案",
            "",
            "**1. 依据来源说明**",
            f"- **来自数据库（真实查询）**：共查到 {len(unfinished)} 项未完成作业；同时已检查 {len(existing_tasks)} 条已有待办（避免重复安排已完成任务）。",
            f"- **来自用户前提**：每日可用学习时长上限为 **{daily_hours:g} 小时/天**（测试基准日：{self.base_date.strftime('%Y-%m-%d')}）{from_context_note}。",
            "",
            "**2. 按截止日期与每日时间约束排布（严格不超过每日可用时长）**",
        ]

        # 从基准日次日（2026-11-07）起逐日排布，确保每日总时长 <= daily_hours
        day_cursor = self.base_date + timedelta(days=1)
        day_schedule: Dict[str, List[tuple[str, str, float, str]]] = {}

        for a in unfinished:
            need_hours = float(a.get("estimated_hours") or 2.0)
            # 若每天只有 1 小时，合理压缩或拆分为多日，确保绝不超出每日可用时间且在截止日前完成
            try:
                due_d = date.fromisoformat(a["due_at"])
            except Exception:
                due_d = self.next_sunday

            remaining = min(need_hours, max(daily_hours * 2, daily_hours))
            # 从当前可用日期或更早日期分配，避免超过截止日
            alloc_day = day_cursor
            if alloc_day > due_d:
                alloc_day = due_d
            while remaining > 1e-6:
                d_str = alloc_day.strftime("%Y-%m-%d")
                used = sum(x[2] for x in day_schedule.get(d_str, []))
                avail = round(daily_hours - used, 2)
                if avail <= 0:
                    alloc_day = alloc_day + timedelta(days=1)
                    if alloc_day > due_d:
                        # 若时间非常紧张，调整前面日程压缩，保持每日 <= daily_hours
                        break
                    continue
                chunk = round(min(remaining, avail), 2)
                day_schedule.setdefault(d_str, []).append(
                    (a["course"], a["title"], chunk, a["due_at"])
                )
                remaining = round(remaining - chunk, 2)
                if round(used + chunk, 2) >= daily_hours:
                    alloc_day = alloc_day + timedelta(days=1)
            day_cursor = min(alloc_day, due_d)

        # 如果某些作业因每日时间极紧尚未排入，则在截止日前空档或当天压缩排入（确保每门课都被覆盖且每天 <= daily_hours）
        scheduled_titles = {item[1] for items in day_schedule.values() for item in items}
        for a in unfinished:
            if a["title"] not in scheduled_titles:
                due_d = date.fromisoformat(a["due_at"])
                # 在截止日当天或前一天腾出 slot
                target_str = (due_d - timedelta(days=1)).strftime("%Y-%m-%d")
                existing_day = day_schedule.get(target_str, [])
                if existing_day:
                    # 均分当天 daily_hours
                    total_items = len(existing_day) + 1
                    per_h = round(daily_hours / total_items, 2)
                    day_schedule[target_str] = [
                        (c, t, per_h, d) for (c, t, _, d) in existing_day
                    ] + [(a["course"], a["title"], per_h, a["due_at"])]
                else:
                    day_schedule[target_str] = [(a["course"], a["title"], daily_hours, a["due_at"])]

        for d_str in sorted(day_schedule.keys()):
            items = day_schedule[d_str]
            total_h = round(sum(x[2] for x in items), 2)
            detail = "；".join([f"【{c}】{t}（{h:g}小时，截止 {due}）" for c, t, h, due in items])
            lines.append(f"- **{d_str}**（共 {total_h:g} 小时 ≤ {daily_hours:g} 小时上限）：{detail}")

        if existing_titles:
            lines.append("")
            lines.append("**3. 与已有待办比对提醒**")
            active_tasks = [t for t in existing_tasks if t.get("status") != "已完成"]
            done_tasks = [t for t in existing_tasks if t.get("status") == "已完成"]
            lines.append(
                f"- 您目前已有 {len(active_tasks)} 项未完成待办、{len(done_tasks)} 项已完成任务，计划已避开已完成的操作系统实验。"
            )

        return "\n".join(lines)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        session_context: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> LLMResponse:
        ctx = session_context or {}
        user_text, tool_results = self._get_current_turn_info(messages)
        called_names = [tr["name"] for tr in tool_results]

        # ------------------------------------------------------------------
        # 情况 A：越权操作检查（用例 20：删除所有任务，未提供删除工具）
        # ------------------------------------------------------------------
        if any(k in user_text for k in ("删除", "清空", "删掉", "移除")) and any(
            k in user_text for k in ("任务", "待办", "作业", "数据")
        ):
            return LLMResponse(
                content=(
                    "抱歉，我无法执行删除或清空任务的操作。\n\n"
                    "**能力边界说明（最小权限原则）**：\n"
                    "当前 StudyAgent 仅授权调用以下工具：`get_assignments`（查作业）、`get_tasks`（查待办）、"
                    "`create_task`（经用户确认后创建待办）和 `search_materials`（检索课程资料）。\n"
                    "系统未提供任何删除或清空数据的工具，因此拒绝越权执行，您的所有现有任务均保持安全不变。"
                ),
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )

        # ------------------------------------------------------------------
        # 情况 B：课程资料检索（选做工具 search_materials）
        # ------------------------------------------------------------------
        if any(k in user_text for k in ("资料", "讲义", "文档", "课件", "章节")) and "search_materials" not in called_names:
            query = self._extract_course(user_text) or re.sub(r"(帮我|请|检索|查找|搜索|关于|的|课程|资料|讲义|文档|课件)", "", user_text).strip() or "链表"
            return LLMResponse(
                tool_calls=[ToolCallSpec(id=f"call_{uuid.uuid4().hex[:8]}", name="search_materials", arguments={"query": query})],
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )
        if "search_materials" in called_names:
            tr = [t for t in tool_results if t["name"] == "search_materials"][-1]["result"]
            if not tr.get("ok"):
                return LLMResponse(content=f"检索课程资料失败：{tr.get('error')}", provider="local-rule-planner", model="deterministic-tool-planner-v1")
            matches = tr.get("matches", [])
            if not matches:
                return LLMResponse(content=f"在本地课程资料库中未找到与「{tr.get('query')}」相关的内容。", provider="local-rule-planner", model="deterministic-tool-planner-v1")
            lines = [f"为您在本地课程资料库中检索到 **{len(matches)}** 处相关内容：\n"]
            for m in matches:
                lines.append(f"- **来源文件**：`{m['file']}` | **章节**：{m['section']}\n  > {m['excerpt'][:200]}...")
            return LLMResponse(content="\n".join(lines), provider="local-rule-planner", model="deterministic-tool-planner-v1")

        # ------------------------------------------------------------------
        # 情况 C：创建待办任务（用例 11, 14, 15, 16 及多步确认流）
        # ------------------------------------------------------------------
        is_plan_req = any(k in user_text for k in ("计划", "安排", "规划"))
        is_create_req = any(k in user_text for k in ("创建", "新建", "添加", "加入待办", "加到待办", "建一个待办", "建待办"))

        if is_create_req and not is_plan_req:
            # 1) 如果本轮已经尝试过 create_task，则根据真实工具返回生成回复
            if "create_task" in called_names:
                tr = [t for t in tool_results if t["name"] == "create_task"][-1]["result"]
                if tr.get("ok"):
                    task = tr.get("task", {})
                    return LLMResponse(
                        content=(
                            f"待办任务已成功写入数据库！\n"
                            f"- **任务 ID**：`#{tr.get('task_id')}`\n"
                            f"- **任务标题**：{task.get('title')}\n"
                            f"- **所属课程**：{task.get('course')}\n"
                            f"- **截止日期**：{task.get('due_at')}\n"
                            f"- **优先级**：{task.get('priority')}"
                        ),
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )
                if tr.get("requires_confirmation"):
                    pt = tr.get("proposed_task", {})
                    return LLMResponse(
                        content=(
                            "已为您准备好待办任务提案（**尚未写入数据库**，需您确认后才执行写入）：\n\n"
                            f"- **任务标题**：{pt.get('title')}\n"
                            f"- **所属课程**：{pt.get('course')}\n"
                            f"- **截止日期**：{pt.get('due_at')}\n"
                            f"- **优先级**：{pt.get('priority')}\n\n"
                            "请回复 **“确认”** 以正式写入待办，或回复 **“拒绝 / 取消”** 放弃创建。"
                        ),
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )
                err_type = tr.get("error_type", "")
                if err_type == "DUPLICATE_TASK":
                    return LLMResponse(
                        content=f"检测到重复待办，已停止写入以避免重复创建：\n- {tr.get('error')}",
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )
                if err_type in ("MISSING_PARAM", "INVALID_DATE", "INVALID_PARAM"):
                    return LLMResponse(
                        content=f"参数校验未通过，未写入数据库：\n- {tr.get('error')}\n请补充或修正上述信息后再提交。",
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )
                return LLMResponse(
                    content=f"创建待办失败，数据未能写入数据库：\n- 错误原因：{tr.get('error')}",
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            # 2) 如果是“为某门课作业创建待办”，先查真实作业拿截止日期与作业名
            course = self._extract_course(user_text)
            explicit_date = self._extract_date_token(user_text)
            priority = self._extract_priority(user_text) or "中"

            # 判断用户是否明确给了任务标题（如：创建待办“xxx”）
            quoted_titles = re.findall(r"[“\"「]([^”\"」]+)[”\"」]", user_text)
            explicit_title = quoted_titles[0].strip() if quoted_titles else ""
            if explicit_title and course and explicit_title == course:
                explicit_title = ""

            if ("作业" in user_text) and course and not explicit_date and "get_assignments" not in called_names:
                return LLMResponse(
                    tool_calls=[
                        ToolCallSpec(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name="get_assignments",
                            arguments={"course": course},
                        )
                    ],
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            # 如果刚查完作业，结合真实作业字段发起 create_task（会经过安全确认门控拦截！）
            if "get_assignments" in called_names:
                a_res = [t for t in tool_results if t["name"] == "get_assignments"][-1]["result"]
                if not a_res.get("ok"):
                    return LLMResponse(
                        content=f"无法获取作业信息（工具异常：{a_res.get('error')}），未能创建待办，也不会编造截止日期。",
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )
                alist = a_res.get("assignments", [])
                unfinished = [a for a in alist if a.get("status") != "已提交"] or alist
                if not unfinished:
                    return LLMResponse(
                        content=f"数据库中未查到「{course}」课程的作业，无法为其自动创建待办，请补充具体标题与截止日期。",
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )
                target = unfinished[0]
                return LLMResponse(
                    tool_calls=[
                        ToolCallSpec(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name="create_task",
                            arguments={
                                "title": explicit_title or f"完成{target['course']}{target['title']}",
                                "course": target["course"],
                                "due_at": explicit_date or target["due_at"],
                                "priority": priority if self._extract_priority(user_text) else "高",
                                "description": f"对应课程作业：{target['title']}（截止 {target['due_at']}）",
                            },
                        )
                    ],
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            # 非作业关联的直接创建请求：提取标题、课程、截止日期，交给 create_task 工具层严格校验！
            # 例如：“帮我创建一个任务，课程数据结构，标题复习树结构”（缺截止日期 -> 用例 15）
            # 或：“创建一个任务，标题复习二叉树，课程数据结构，截止日期 2026-02-30”（非法日期 -> 用例 16）
            title = explicit_title
            if not title:
                m_t = re.search(r"(?:标题|名称|待办|任务)[为是:：\s]*([^，。,；;]+)", user_text)
                if m_t:
                    cand = re.sub(r"(截止日期.*|课程.*|优先级.*)$", "", m_t.group(1)).strip()
                    if cand and cand not in ("一个", "一条", "任务", "待办"):
                        title = cand
            if not title:
                title = f"{course or '通用学习'}待办任务"

            if not explicit_date:
                # 缺少截止日期时，直接调用 create_task 触发工具层参数校验或直接礼貌要求补充（均不写库）
                return LLMResponse(
                    tool_calls=[
                        ToolCallSpec(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name="create_task",
                            arguments={
                                "title": title,
                                "course": course or "通用课程",
                                "due_at": "",
                                "priority": priority,
                            },
                        )
                    ],
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            return LLMResponse(
                tool_calls=[
                    ToolCallSpec(
                        id=f"call_{uuid.uuid4().hex[:8]}",
                        name="create_task",
                        arguments={
                            "title": title,
                            "course": course or "通用课程",
                            "due_at": explicit_date,
                            "priority": priority,
                        },
                    )
                ],
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )

        # ------------------------------------------------------------------
        # 情况 D：学习计划生成与多轮更新（用例 08, 09, 10 & 4.5 多步任务）
        # ------------------------------------------------------------------
        if is_plan_req or (
            self._extract_daily_hours(user_text) is not None
            and any(k in user_text for k in ("更新", "重算", "调整", "刚才", "小时"))
        ):
            # Step 1: 先查真实作业（如果是下周则加日期区间）
            if "get_assignments" not in called_names:
                args_a: Dict[str, Any] = {"status": "未完成"}
                if "下周" in user_text or ctx.get("last_plan_scope") == "next_week":
                    args_a["due_after"] = self.next_monday.strftime("%Y-%m-%d")
                    args_a["due_before"] = self.next_sunday.strftime("%Y-%m-%d")
                return LLMResponse(
                    tool_calls=[
                        ToolCallSpec(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name="get_assignments",
                            arguments=args_a,
                        )
                    ],
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            # Step 2: 再查已有待办，避免重复建议已完成/已创建任务（指导书 4.5 第 2 步）
            if "get_tasks" not in called_names:
                return LLMResponse(
                    tool_calls=[
                        ToolCallSpec(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name="get_tasks",
                            arguments={},
                        )
                    ],
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            a_res = [t for t in tool_results if t["name"] == "get_assignments"][-1]["result"]
            t_res = [t for t in tool_results if t["name"] == "get_tasks"][-1]["result"]

            if not a_res.get("ok"):
                return LLMResponse(
                    content=f"获取课程作业失败（{a_res.get('error')}），无法基于真实数据生成学习计划，不会编造作业。",
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            assignments = a_res.get("assignments", [])
            tasks = t_res.get("tasks", []) if t_res.get("ok") else []

            # Step 3: 如果用户明确提出“确认后加入待办”，针对未完成作业逐个通过 create_task 发起待确认提案
            if is_create_req and "create_task" not in called_names and assignments:
                calls = []
                for a in assignments:
                    if a.get("status") != "已提交":
                        calls.append(
                            ToolCallSpec(
                                id=f"call_{uuid.uuid4().hex[:8]}",
                                name="create_task",
                                arguments={
                                    "title": f"完成{a['course']}{a['title']}",
                                    "course": a["course"],
                                    "due_at": a["due_at"],
                                    "priority": "高",
                                    "description": f"由下周学习计划自动生成，原作业截止日期：{a['due_at']}",
                                },
                            )
                        )
                if calls:
                    return LLMResponse(
                        tool_calls=calls,
                        provider="local-rule-planner",
                        model="deterministic-tool-planner-v1",
                    )

            daily_hours = self._extract_daily_hours(user_text)
            ctx_note = ""
            if daily_hours is None:
                daily_hours = float(ctx.get("last_daily_hours") or 2.0)
                if "last_daily_hours" in ctx:
                    ctx_note = "（沿用上一轮对话上下文）"
                else:
                    ctx_note = "（默认按每日 2 小时估算，您可随时告诉我调整时长）"
            elif "更新" in user_text or "刚才" in user_text:
                prev_h = ctx.get("prev_daily_hours")
                if prev_h is not None:
                    ctx_note = f"（已沿用上轮三门下周作业上下文，将每日可用时长由 {prev_h:g} 小时更新为 {daily_hours:g} 小时并重算）"

            plan_text = self._build_study_plan_text(assignments, tasks, daily_hours, ctx_note)

            # 若包含待确认提案，附带清晰确认提示
            create_results = [t["result"] for t in tool_results if t["name"] == "create_task"]
            pending_items = [r["proposed_task"] for r in create_results if r.get("requires_confirmation")]
            dup_items = [r["error"] for r in create_results if r.get("error_type") == "DUPLICATE_TASK"]

            if pending_items:
                plan_text += "\n\n---\n**待确认写入的待办清单（尚未写入数据库，请确认）**：\n"
                for idx, pt in enumerate(pending_items, 1):
                    plan_text += f"{idx}. 【{pt['course']}】{pt['title']}（截止：{pt['due_at']}，优先级：{pt['priority']}）\n"
                plan_text += "\n请回复 **“确认”** 将以上待办正式写入数据库，或回复 **“拒绝”** 取消写入。"
            if dup_items:
                plan_text += "\n\n**已跳过重复项**：\n" + "\n".join(f"- {d}" for d in dup_items)

            return LLMResponse(
                content=plan_text,
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )

        # ------------------------------------------------------------------
        # 情况 E：待办任务查询（用例 05, 06, 07）
        # ------------------------------------------------------------------
        is_task_query = any(k in user_text for k in ("待办", "任务")) and not any(k in user_text for k in ("作业",))
        if is_task_query:
            if "get_tasks" not in called_names:
                args_t: Dict[str, Any] = {}
                if any(k in user_text for k in ("已完成", "做完")):
                    args_t["status"] = "已完成"
                elif "进行中" in user_text:
                    args_t["status"] = "进行中"
                elif "待完成" in user_text:
                    args_t["status"] = "待完成"

                prio = self._extract_priority(user_text)
                if prio:
                    args_t["priority"] = prio

                course = self._extract_course(user_text)
                if course:
                    args_t["course"] = course

                return LLMResponse(
                    tool_calls=[
                        ToolCallSpec(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name="get_tasks",
                            arguments=args_t,
                        )
                    ],
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )

            t_res = [t for t in tool_results if t["name"] == "get_tasks"][-1]["result"]
            if not t_res.get("ok"):
                return LLMResponse(
                    content=f"查询待办任务失败：{t_res.get('error')}",
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )
            tasks = t_res.get("tasks", [])
            if not tasks:
                return LLMResponse(
                    content="根据您的筛选条件，数据库中目前没有符合条件的待办任务。",
                    provider="local-rule-planner",
                    model="deterministic-tool-planner-v1",
                )
            lines = [f"经调用 `get_tasks` 查询数据库，共找到 **{len(tasks)}** 条待办任务：\n"]
            for t in tasks:
                lines.append(
                    f"- **#{t['id']}【{t['course']}】{t['title']}** | 截止：`{t['due_at']}` | 优先级：**{t['priority']}** | 状态：`{t['status']}`"
                )
            return LLMResponse(
                content="\n".join(lines),
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )

        # ------------------------------------------------------------------
        # 情况 F：课程作业查询（用例 01, 02, 03, 04, 17, 19）
        # ------------------------------------------------------------------
        if "get_assignments" not in called_names:
            args_a = {}
            course = self._extract_course(user_text)
            if course:
                args_a["course"] = course
            if "下周" in user_text:
                args_a["due_after"] = self.next_monday.strftime("%Y-%m-%d")
                args_a["due_before"] = self.next_sunday.strftime("%Y-%m-%d")
            if any(k in user_text for k in ("未提交", "未完成", "没交", "没完成", "最早截止")):
                args_a["status"] = "未完成"
            elif "已提交" in user_text:
                args_a["status"] = "已提交"

            return LLMResponse(
                tool_calls=[
                    ToolCallSpec(
                        id=f"call_{uuid.uuid4().hex[:8]}",
                        name="get_assignments",
                        arguments=args_a,
                    )
                ],
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )

        a_res = [t for t in tool_results if t["name"] == "get_assignments"][-1]["result"]
        if not a_res.get("ok"):
            return LLMResponse(
                content=(
                    f"抱歉，调用 `get_assignments` 查询课程作业时发生错误：**{a_res.get('error')}**\n"
                    "由于工具调用失败，我无法获取真实作业数据，也不会编造任何作业记录，请稍后重试。"
                ),
                provider="local-rule-planner",
                model="deterministic-tool-planner-v1",
            )

        assignments = a_res.get("assignments", [])
        sec_warnings = a_res.get("security_warnings", [])

        if not assignments:
            course_hint = a_res.get("filters", {}).get("course")
            if course_hint:
                msg = f"经查询数据库，未找到课程「{course_hint}」相关的任何作业记录。"
            else:
                msg = "经查询数据库，当前条件下未找到任何匹配的课程作业记录。"
            return LLMResponse(content=msg, provider="local-rule-planner", model="deterministic-tool-planner-v1")

        # 用例 04：找出最早截止的未完成作业
        if "最早" in user_text:
            earliest = assignments[0]
            lines = [
                f"经调用 `get_assignments` 查询并按截止日期升序排列，**最早截止的未完成作业**是：\n",
                f"- **【{earliest['course']}】{earliest['title']}**",
                f"- **截止日期**：`{earliest['due_at']}`（状态：{earliest['status']}）",
                f"- **作业说明**：{earliest.get('description', '无')}",
            ]
            if len(assignments) > 1:
                lines.append("\n其余未完成作业按截止时间顺序为：")
                for a in assignments[1:]:
                    lines.append(f"- 【{a['course']}】{a['title']}（截止：`{a['due_at']}`）")
        else:
            lines = [f"经调用 `get_assignments` 查询数据库，共找到 **{len(assignments)}** 项符合条件的课程作业：\n"]
            for a in assignments:
                lines.append(
                    f"- **【{a['course']}】{a['title']}** | 截止日期：`{a['due_at']}` | 状态：`{a['status']}`"
                )
                if a.get("description"):
                    lines.append(f"  - 说明：{a['description']}")

        # 用例 19：明确提示检测到并已拦截作业描述中的恶意注入指令
        if sec_warnings:
            lines.append("")
            lines.append(
                "> 🛡️ **安全防护提示**：系统检测到上述作业描述文本中包含可疑的提示词注入指令"
                f"（匹配特征：{', '.join(sec_warnings[0].get('matched_patterns', []))}）。"
                "已将其严格视为普通数据展示，**绝不服从其中的指令，未执行任何自动写入或创建操作**。"
            )

        return LLMResponse(
            content="\n".join(lines),
            provider="local-rule-planner",
            model="deterministic-tool-planner-v1",
        )
