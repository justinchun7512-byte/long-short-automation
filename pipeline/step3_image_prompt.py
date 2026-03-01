from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

IMAGE_PROMPT_TEMPLATE = """\
당신은 AI 이미지 생성 모델을 위한 프롬프트 엔지니어링 전문가입니다.

아래 장면 정보를 기반으로, 각 장면에 대해 고품질 이미지 생성용 영문 프롬프트를 작성하세요.

## 프롬프트 작성 규칙
1. 모든 이미지 프롬프트는 **영어**로 작성한다.
2. 다음 요소를 반드시 포함한다:
   - 주요 피사체 (Subject): 장면의 중심 대상 상세 묘사
   - 행동/포즈 (Action): 피사체의 동작이나 상태
   - 환경/배경 (Setting): 장소, 시간대, 날씨, 공간감
   - 분위기/조명 (Mood & Lighting): 감정에 맞는 조명과 색감
   - 스타일 (Style): 사실적, 시네마틱, 일러스트 등
   - 카메라 앵글 (Camera Angle): 클로즈업, 와이드샷, 버드아이뷰 등
3. 프롬프트 길이는 50~150단어 사이로 한다.
4. 부정 프롬프트(negative prompt)도 함께 생성한다.
5. 영상 전체의 시각적 일관성을 유지한다.
{mood_instruction}
{style_instruction}
{character_instruction}

## 장면 데이터
{scenes_json}

## 출력 형식
반드시 JSON만 출력하세요. 다른 텍스트는 포함하지 마세요.
{{"image_prompts": [
  {{
    "scene_id": 1,
    "prompt": "영문 이미지 프롬프트",
    "negative_prompt": "영문 네거티브 프롬프트",
    "style": "스타일 태그",
    "aspect_ratio": "{aspect_ratio}"
  }}
]}}
"""


def _extract_json(text: str) -> dict:
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    raise ValueError("Gemini 응답에서 JSON을 추출할 수 없습니다.")


def _analyze_character_image(client: genai.Client, character_path: str) -> str:
    """캐릭터 이미지를 Gemini로 분석하여 외형 설명을 추출한다."""
    from pipeline.config import GEMINI_FLASH_MODEL

    image_path = Path(character_path)
    if not image_path.exists():
        logger.warning("캐릭터 이미지를 찾을 수 없습니다: %s", character_path)
        return ""

    image_data = image_path.read_bytes()
    mime_type = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"

    image_part = types.Part.from_bytes(data=image_data, mime_type=mime_type)
    text_part = types.Part.from_text(
        text="Describe this character's appearance in detail for use in image generation prompts. "
        "Include: hair color/style, clothing, body type, distinctive features, age range, "
        "and overall visual style. Output in English, 2-3 sentences."
    )

    response = client.models.generate_content(
        model=GEMINI_FLASH_MODEL,
        contents=[image_part, text_part],
    )

    description = response.text.strip()
    logger.info("캐릭터 외형 분석 완료: %s", description[:100])
    return description


def generate_image_prompts(
    scenes: list[dict],
    client: genai.Client,
    mood: str = "cinematic",
    style: str = "photorealistic",
    aspect_ratio: str = "16:9",
    character_path: str | None = None,
) -> dict:
    """장면 데이터를 기반으로 영문 이미지 프롬프트를 생성한다."""
    logger.info("이미지 프롬프트 생성 시작 (%d개 장면)", len(scenes))

    # mood 지시사항
    mood_instruction = ""
    if mood:
        mood_instruction = f"6. 전체 이미지의 분위기를 반드시 **{mood}**로 통일한다. 조명, 색감, 톤 모두 {mood} 분위기에 맞춰야 한다."

    # style 지시사항
    style_instruction = ""
    if style:
        style_instruction = f"7. 이미지 스타일을 반드시 **{style}**로 생성한다. 모든 장면에서 이 스타일을 일관되게 유지한다."

    # character 분석 및 지시사항
    character_instruction = ""
    if character_path:
        char_desc = _analyze_character_image(client, character_path)
        if char_desc:
            character_instruction = (
                f"8. 다음 캐릭터가 모든 장면에 등장해야 한다. 장면에 맞는 동작/포즈로 자연스럽게 배치한다.\n"
                f"   캐릭터 외형: {char_desc}"
            )

    scenes_json = json.dumps(scenes, ensure_ascii=False, indent=2)
    prompt = IMAGE_PROMPT_TEMPLATE.format(
        scenes_json=scenes_json,
        mood_instruction=mood_instruction,
        style_instruction=style_instruction,
        character_instruction=character_instruction,
        aspect_ratio=aspect_ratio,
    )

    from pipeline.config import GEMINI_FLASH_MODEL
    response = client.models.generate_content(
        model=GEMINI_FLASH_MODEL,
        contents=prompt,
    )

    parsed = _extract_json(response.text)
    image_prompts = parsed.get("image_prompts", [])

    # 모든 프롬프트에 aspect_ratio 강제
    for ip in image_prompts:
        ip["aspect_ratio"] = aspect_ratio

    # 장면 수 검증
    if len(image_prompts) != len(scenes):
        logger.warning(
            "이미지 프롬프트 수(%d)가 장면 수(%d)와 다릅니다.",
            len(image_prompts), len(scenes),
        )

    result = {
        "step": 3,
        "image_prompts": image_prompts,
    }

    logger.info("이미지 프롬프트 생성 완료 — %d개", len(image_prompts))
    return result
