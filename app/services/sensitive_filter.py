import re

from app.config import settings


def _build_words() -> list[str]:
    raw = settings.sensitive_words.strip()
    if not raw:
        return []
    return [w.strip() for w in raw.split(",") if w.strip()]


def check_text(text: str) -> None:
    words = _build_words()
    if not words:
        return
    for w in words:
        if re.search(re.escape(w), text, flags=re.IGNORECASE):
            raise ValueError("sensitive_word")
