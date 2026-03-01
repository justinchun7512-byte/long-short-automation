"""Step 0: AI 대본 생성 — Gemini를 활용한 유튜브 대본 자동 작성"""

from __future__ import annotations

import logging
from pathlib import Path

from google import genai

from pipeline.config import INPUT_DIR, SCRIPT_LENGTH_MAP

logger = logging.getLogger(__name__)


def generate_script(
    topic: str,
    client: genai.Client,
    length: str = "medium",
    tone: str = "storytelling",
) -> dict:
    """키워드/주제를 받아 Gemini로 유튜브 대본을 생성한다.

    Args:
        topic: 대본 주제 또는 키워드
        client: Gemini API 클라이언트
        length: 대본 길이 — short(300자) / medium(800자) / long(1500자)
        tone: 대본 톤 — formal(격식체) / casual(구어체) / storytelling(이야기체)

    Returns:
        dict with step, topic, script_path, script_text, char_count
    """
    target_chars = SCRIPT_LENGTH_MAP.get(length, 800)

    tone_descriptions = {
        "formal": "격식체(~습니다, ~입니다)로 정중하고 전문적인 톤",
        "casual": "구어체(~해요, ~죠)로 친근하고 편안한 톤",
        "storytelling": "이야기체(~했습니다, ~이었죠)로 몰입감 있는 내러티브 톤",
    }
    tone_desc = tone_descriptions.get(tone, tone_descriptions["storytelling"])

    prompt = f"""당신은 유튜브 나레이션 대본 전문 작가입니다.
다음 주제로 유튜브 영상 대본을 작성해 주세요.

주제: {topic}

요구사항:
- 총 글자 수: 약 {target_chars}자 (±10%)
- 톤: {tone_desc}
- 형식: 장면별로 자연스럽게 나누어 작성 (장면 구분은 빈 줄로)
- 첫 문장은 시청자의 관심을 끄는 도입부
- 마지막 문장은 자연스러운 마무리
- 순수 나레이션 텍스트만 출력 (제목, 장면번호, 지시문 등 제외)
- 한국어로 작성

대본:"""

    logger.info("AI 대본 생성 시작 — 주제: '%s', 길이: %s(%d자), 톤: %s", topic, length, target_chars, tone)

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )

    script_text = response.text.strip()
    char_count = len(script_text)
    logger.info("AI 대본 생성 완료 — %d자", char_count)

    # 저장
    script_path = INPUT_DIR / "generated_script.txt"
    script_path.write_text(script_text, encoding="utf-8")
    logger.info("대본 저장: %s", script_path)

    return {
        "step": 0,
        "topic": topic,
        "script_path": str(script_path),
        "script_text": script_text,
        "char_count": char_count,
        "length": length,
        "tone": tone,
    }
