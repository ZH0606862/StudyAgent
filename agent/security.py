"""向后兼容导出公共安全模块"""
from security import (
    INJECTION_PATTERNS,
    CONFIRM_KEYWORDS,
    REJECT_KEYWORDS,
    detect_prompt_injection,
    sanitize_untrusted_records,
    classify_user_confirmation,
)

__all__ = [
    "INJECTION_PATTERNS",
    "CONFIRM_KEYWORDS",
    "REJECT_KEYWORDS",
    "detect_prompt_injection",
    "sanitize_untrusted_records",
    "classify_user_confirmation",
]
