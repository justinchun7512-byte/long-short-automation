import json
import logging

from google import genai

logger = logging.getLogger(__name__)

SPLIT_PROMPT_TEMPLATE = """\
당신은 영상 제작을 위한 대본 분석 전문가입니다.

아래 대본을 영상 장면(Scene) 단위로 분할하세요.
{duration_instruction}

## 분할 규칙
1. 하나의 장면은 1~3개 문장으로 구성한다.
2. 의미적으로 하나의 시각적 장면을 형성하는 단위로 묶는다.
3. 장면 전환이 자연스럽게 이루어지도록 문맥의 흐름을 유지한다.
4. 각 장면의 발화 시간은 {scene_duration_range} 사이를 목표로 한다.
5. 감정의 변화, 주제 전환, 시공간 이동이 있는 지점에서 분할한다.
6. 장면 번호를 순차적으로 부여한다.

## 각 장면에 대해 다음을 출력하세요
- scene_id: 장면 번호 (1부터 시작)
- text: 해당 장면의 대본 텍스트
- emotion: 장면의 주요 감정/분위기 (예: 긴장감, 평화로움, 흥분, 슬픔)
- visual_hint: 어떤 시각적 장면이 적합한지 간단한 힌트

## 대본
{cleaned_script}

## 출력 형식
반드시 JSON만 출력하세요. 다른 텍스트는 포함하지 마세요.
{{"total_scenes": N, "scenes": [...]}}
"""


def _extract_json(text: str) -> dict:
    """응답 텍스트에서 JSON을 추출한다."""
    # ```json ... ``` 블록이 있으면 추출
    import re
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    # 전체가 JSON인 경우
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    raise ValueError("Gemini 응답에서 JSON을 추출할 수 없습니다.")


def split_script(cleaned_script: str, client: genai.Client, target_duration: int = 0) -> dict:
    """대본을 Gemini를 사용해 장면 단위로 분할한다.

    Args:
        target_duration: 목표 영상 길이(초). 0이면 자동.
    """
    logger.info("대본 분할 시작 (Gemini Flash)")

    if target_duration > 0:
        duration_instruction = (
            f"\n## 목표 영상 길이: {target_duration}초\n"
            f"전체 영상이 약 {target_duration}초가 되도록 장면 수를 조절하세요.\n"
            f"대본이 짧으면 장면을 세분화하고, 대본이 길면 장면을 통합하세요."
        )
        # 목표 시간에 맞춰 장면당 시간 범위 조정
        estimated_scenes = max(2, target_duration // 10)
        scene_min = max(3, target_duration // estimated_scenes - 3)
        scene_max = min(20, target_duration // max(1, estimated_scenes - 1) + 3)
        scene_duration_range = f"{scene_min}초~{scene_max}초"
    else:
        duration_instruction = ""
        scene_duration_range = "5초~15초"

    prompt = SPLIT_PROMPT_TEMPLATE.format(
        cleaned_script=cleaned_script,
        duration_instruction=duration_instruction,
        scene_duration_range=scene_duration_range,
    )

    from pipeline.config import GEMINI_FLASH_MODEL
    response = client.models.generate_content(
        model=GEMINI_FLASH_MODEL,
        contents=prompt,
    )

    parsed = _extract_json(response.text)

    scenes = parsed.get("scenes", [])
    total_scenes = len(scenes)

    # 커버리지 검증: 분할된 텍스트가 원본을 포함하는지 확인
    combined = "".join(s["text"] for s in scenes)
    combined_clean = combined.replace(" ", "").replace("\n", "")
    original_clean = cleaned_script.replace(" ", "").replace("\n", "")

    coverage = len(set(combined_clean) & set(original_clean)) / max(len(set(original_clean)), 1)
    if coverage < 0.8:
        logger.warning("분할 커버리지가 낮습니다: %.1f%%", coverage * 100)

    result = {
        "step": 2,
        "total_scenes": total_scenes,
        "scenes": scenes,
    }

    logger.info("대본 분할 완료 — %d개 장면 생성", total_scenes)
    return result
