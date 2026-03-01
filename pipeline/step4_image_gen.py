from __future__ import annotations

import logging
import time
from pathlib import Path

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 5


def generate_images(
    image_prompts: list[dict],
    client: genai.Client,
    output_dir: Path,
    character_image_path: str | None = None,
) -> dict:
    """Gemini 이미지 생성 API로 이미지를 생성한다."""
    from pipeline.config import GEMINI_IMAGE_MODEL

    logger.info("이미지 생성 시작 (%d개, 모델: %s)", len(image_prompts), GEMINI_IMAGE_MODEL)

    # 캐릭터 참조 이미지 준비
    character_part = None
    if character_image_path:
        char_path = Path(character_image_path)
        if char_path.exists():
            image_data = char_path.read_bytes()
            mime_type = "image/png" if char_path.suffix.lower() == ".png" else "image/jpeg"
            character_part = types.Part.from_bytes(data=image_data, mime_type=mime_type)
            logger.info("캐릭터 참조 이미지 로드: %s", char_path.name)
        else:
            logger.warning("캐릭터 이미지를 찾을 수 없습니다: %s", character_image_path)

    generated_images = []

    for ip in image_prompts:
        scene_id = ip["scene_id"]
        prompt_text = ip["prompt"]
        file_name = f"scene_{scene_id:03d}.png"
        file_path = output_dir / file_name

        success = False
        attempts = 0

        for attempt in range(1, MAX_RETRIES + 1):
            attempts = attempt
            try:
                logger.info("장면 %d 이미지 생성 (시도 %d/%d)", scene_id, attempt, MAX_RETRIES)

                # 캐릭터 이미지가 있으면 멀티모달 전달
                if character_part:
                    contents = [
                        character_part,
                        types.Part.from_text(
                            text=f"Include this character in the scene with appropriate pose: {prompt_text}"
                        ),
                    ]
                else:
                    contents = prompt_text

                response = client.models.generate_content(
                    model=GEMINI_IMAGE_MODEL,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                    ),
                )

                # 응답에서 이미지 데이터 추출
                image_saved = False
                if response.candidates:
                    for part in response.candidates[0].content.parts:
                        if part.inline_data and part.inline_data.mime_type.startswith("image/"):
                            file_path.write_bytes(part.inline_data.data)
                            image_saved = True
                            break

                if image_saved:
                    file_size_kb = file_path.stat().st_size / 1024
                    success = True
                    logger.info("장면 %d 이미지 저장: %s (%.1f KB)", scene_id, file_name, file_size_kb)
                    break
                else:
                    logger.warning("장면 %d: 응답에 이미지 데이터가 없습니다.", scene_id)

            except Exception as e:
                logger.warning("장면 %d 이미지 생성 실패 (시도 %d): %s", scene_id, attempt, e)
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_DELAY_SECONDS)

        status = "success" if success else "failed"
        file_size_kb = file_path.stat().st_size / 1024 if success else 0

        generated_images.append({
            "scene_id": scene_id,
            "file_path": str(file_path),
            "file_size_kb": round(file_size_kb, 1),
            "generation_attempts": attempts,
            "status": status,
        })

        # rate limit 방지
        if success and len(image_prompts) > 1:
            time.sleep(2)

    success_count = sum(1 for img in generated_images if img["status"] == "success")
    logger.info("이미지 생성 완료 — %d/%d 성공", success_count, len(generated_images))

    return {
        "step": 4,
        "generated_images": generated_images,
    }
