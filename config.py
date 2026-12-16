"""
StudyAgent 全局配置模块
负责加载环境变量、LLM 连接参数、测试基准日期及安全边界常量。
注意：严禁在代码或日志中明文输出 API Key。
"""
import os
from datetime import date, datetime
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.environ.get(
    "STUDYAGENT_DB_PATH",
    os.path.join(BASE_DIR, "studyagent.db"),
)
MATERIALS_DIR = os.path.join(BASE_DIR, "data", "materials")
LOGS_DIR = os.path.join(BASE_DIR, "logs")

# 附录 C.1 规定的测试基准日期：2026-11-06（下周为 2026-11-09 至 2026-11-15）
DEFAULT_BASE_DATE_STR = os.environ.get("STUDYAGENT_BASE_DATE", "2026-11-06")

# Agent 运行边界常量
MAX_AGENT_STEPS = 8          # 单轮最大工具调用步数，防止死循环
TOOL_TIMEOUT_SECONDS = 10.0  # 工具调用默认超时时间（秒）
MAX_HISTORY_TURNS = 12       # 保留的最近对话轮数

PRIORITY_OPTIONS = ("高", "中", "低")
TASK_STATUS_OPTIONS = ("待完成", "进行中", "已完成")
ASSIGNMENT_STATUS_OPTIONS = ("未完成", "已提交")


def get_base_date(override: str | None = None) -> date:
    """获取当前运行基准日期（默认 2026-11-06 以便与附录 C 评估一致）"""
    val = (override or os.environ.get("STUDYAGENT_BASE_DATE", DEFAULT_BASE_DATE_STR)).strip()
    if val.lower() == "real":
        return date.today()
    try:
        return datetime.strptime(val, "%Y-%m-%d").date()
    except ValueError:
        return date(2026, 11, 6)


def get_llm_config() -> dict:
    """读取 LLM 运行配置（兼容 DeepSeek / OpenAI / Ollama）"""
    api_key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    if api_key.startswith("your_") or api_key == "":
        api_key = ""

    base_url = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1").strip()
    model = os.environ.get("LLM_MODEL", "deepseek-chat").strip()
    mode = os.environ.get("STUDYAGENT_MODE", "auto").strip().lower()

    return {
        "mode": mode,
        "api_key": api_key,
        "has_api_key": bool(api_key),
        "base_url": base_url,
        "model": model,
    }
