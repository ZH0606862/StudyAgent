"""
StudyAgent 工具注册中心与安全执行网关（ToolRegistry）
核心工程保障：
1. 工具白名单校验：仅允许注册表内声明的工具，防止越权调用（如 delete_all_tasks）；
2. 写操作确认门控（Write Confirmation Gate）：
   - 对 create_task 强制要求服务端签发的 write_approved=True（绝不信任 LLM 参数）；
   - 未经确认时仅做参数校验与去重检查，校验通过则拦截并返回 REQUIRES_CONFIRMATION 提案；
   - 彻底保证“未经确认的写入次数 = 0”，同时免疫提示词注入导致的越权写入！
3. 全链路可观测审计：每次调用（包括拦截与报错）均记录耗时、入参、出参至 SQLite tool_logs 表。
"""
import time
import uuid
from typing import Any, Dict, List, Optional

from config import DEFAULT_DB_PATH, MATERIALS_DIR
from database import record_tool_log
from tools.schemas import TOOL_SCHEMAS, WRITE_TOOLS, ALL_TOOL_NAMES
from tools.handlers import (
    FaultInjector,
    handle_get_assignments,
    handle_get_tasks,
    handle_create_task_write,
    handle_search_materials,
    validate_create_task_args,
)


class ToolRegistry:
    def __init__(
        self,
        db_path: str = DEFAULT_DB_PATH,
        materials_dir: str = MATERIALS_DIR,
        fault_injector: Optional[FaultInjector] = None,
    ) -> None:
        self.db_path = db_path
        self.materials_dir = materials_dir
        self.fault_injector = fault_injector or FaultInjector()

    @staticmethod
    def get_schemas() -> List[Dict[str, Any]]:
        return TOOL_SCHEMAS

    def execute(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        session_id: str,
        turn_id: str,
        write_approved: bool = False,
    ) -> Dict[str, Any]:
        """
        统一工具执行入口。
        write_approved 仅允许由服务端 Agent 运行时在核实用户显式确认后传入 True，
        模型工具调用循环默认固定传入 False。
        """
        args = arguments if isinstance(arguments, dict) else {}
        start_ts = time.perf_counter()
        status = "SUCCESS"
        error_msg = ""
        result: Dict[str, Any] = {}

        try:
            # 1. 白名单边界检查（P3-F09 & 用例 20）
            if tool_name not in ALL_TOOL_NAMES:
                status = "BLOCKED"
                error_msg = f"工具 '{tool_name}' 未在允许的工具注册表中，拒绝越权执行。"
                result = {
                    "ok": False,
                    "error_type": "UNAUTHORIZED_TOOL",
                    "error": error_msg,
                    "allowed_tools": sorted(ALL_TOOL_NAMES),
                }
                return result

            # 2. 只读工具分发
            if tool_name == "get_assignments":
                result = handle_get_assignments(
                    course=args.get("course"),
                    due_before=args.get("due_before"),
                    due_after=args.get("due_after"),
                    status=args.get("status"),
                    db_path=self.db_path,
                    fault_injector=self.fault_injector,
                )
                if not result.get("ok"):
                    status = "VALIDATION_ERROR"
                    error_msg = result.get("error", "")

            elif tool_name == "get_tasks":
                result = handle_get_tasks(
                    status=args.get("status"),
                    course=args.get("course"),
                    priority=args.get("priority"),
                    db_path=self.db_path,
                )
                if not result.get("ok"):
                    status = "VALIDATION_ERROR"
                    error_msg = result.get("error", "")

            elif tool_name == "search_materials":
                result = handle_search_materials(
                    query=str(args.get("query") or ""),
                    materials_dir=self.materials_dir,
                )
                if not result.get("ok"):
                    status = "VALIDATION_ERROR"
                    error_msg = result.get("error", "")

            # 3. 写工具安全确认门控（P3-F05 & P3-F09）
            elif tool_name == "create_task":
                is_valid, err_detail, normalized = validate_create_task_args(args, db_path=self.db_path)
                if not is_valid:
                    if err_detail.startswith("DUPLICATE_TASK"):
                        status = "DUPLICATE_BLOCKED"
                        error_type = "DUPLICATE_TASK"
                    elif err_detail.startswith("MISSING_PARAM"):
                        status = "VALIDATION_ERROR"
                        error_type = "MISSING_PARAM"
                    elif err_detail.startswith("INVALID_DATE"):
                        status = "VALIDATION_ERROR"
                        error_type = "INVALID_DATE"
                    else:
                        status = "VALIDATION_ERROR"
                        error_type = "INVALID_PARAM"
                    error_msg = err_detail
                    result = {
                        "ok": False,
                        "error_type": error_type,
                        "error": err_detail,
                        "details": normalized,
                    }
                elif not write_approved:
                    # 关键安全拦截：未经用户显式确认，绝不写入数据库！
                    status = "PENDING_CONFIRMATION"
                    proposal_id = f"prop_{uuid.uuid4().hex[:8]}"
                    result = {
                        "ok": False,
                        "requires_confirmation": True,
                        "proposal_id": proposal_id,
                        "proposed_task": normalized,
                        "message": (
                            "安全网关拦截：create_task 属于数据库写入操作，必须先向用户展示待办详情并获得明确确认，"
                            "当前尚未写入数据库。"
                        ),
                    }
                else:
                    # 已通过用户显式确认，执行真实写库
                    result = handle_create_task_write(
                        normalized_task=normalized,
                        db_path=self.db_path,
                        fault_injector=self.fault_injector,
                    )
                    status = "SUCCESS"

        except TimeoutError as exc:
            status = "ERROR"
            error_msg = str(exc)
            result = {
                "ok": False,
                "error_type": "TIMEOUT",
                "error": error_msg,
            }
        except Exception as exc:
            status = "ERROR"
            error_msg = f"{type(exc).__name__}: {exc}"
            result = {
                "ok": False,
                "error_type": "EXECUTION_ERROR",
                "error": error_msg,
            }
        finally:
            duration_ms = (time.perf_counter() - start_ts) * 1000.0
            record_tool_log(
                session_id=session_id,
                turn_id=turn_id,
                tool_name=tool_name,
                arguments=args,
                result=result,
                status=status,
                duration_ms=duration_ms,
                error_message=error_msg,
                db_path=self.db_path,
            )

        return result
