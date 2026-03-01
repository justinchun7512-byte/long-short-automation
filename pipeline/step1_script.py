from __future__ import annotations

import re
import logging
from pathlib import Path

from pipeline.config import KOREAN_SYLLABLES_PER_MINUTE

logger = logging.getLogger(__name__)


def _count_korean_syllables(text: str) -> int:
    """한글 음절(가~힣) 개수를 센다."""
    return sum(1 for ch in text if "\uac00" <= ch <= "\ud7a3")


def _detect_language(text: str) -> str:
    """한글 비율로 언어를 감지한다."""
    total = len(text.strip())
    if total == 0:
        return "unknown"
    korean_count = _count_korean_syllables(text)
    ratio = korean_count / total
    if ratio > 0.3:
        return "ko"
    return "en"


def load_and_clean(file_path: str | Path) -> dict:
    """대본 파일을 읽어 정규화하고 메타데이터를 생성한다."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"대본 파일을 찾을 수 없습니다: {path}")

    raw_script = path.read_text(encoding="utf-8")
    logger.info("대본 파일 로드 완료: %s (%d자)", path.name, len(raw_script))

    # 정규화: 중복 공백/줄바꿈 제거, 앞뒤 공백 제거
    cleaned = raw_script.strip()
    cleaned = re.sub(r"[ \t]+", " ", cleaned)        # 연속 공백 → 단일 공백
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)     # 3줄 이상 빈 줄 → 2줄
    cleaned = re.sub(r"[^\S\n]+\n", "\n", cleaned)   # 줄 끝 공백 제거

    language = _detect_language(cleaned)
    total_chars = len(cleaned)

    # 예상 발화 시간 (한국어: 음절 기반, 영어: 단어 기반 ~150wpm)
    if language == "ko":
        syllables = _count_korean_syllables(cleaned)
        estimated_duration = syllables / KOREAN_SYLLABLES_PER_MINUTE * 60
    else:
        word_count = len(cleaned.split())
        estimated_duration = word_count / 150 * 60

    result = {
        "step": 1,
        "raw_script": raw_script,
        "cleaned_script": cleaned,
        "metadata": {
            "language": language,
            "total_characters": total_chars,
            "estimated_duration_seconds": round(estimated_duration, 1),
        },
    }

    logger.info(
        "대본 정규화 완료 — 언어: %s, 글자수: %d, 예상 발화: %.1f초",
        language, total_chars, estimated_duration,
    )
    return result
