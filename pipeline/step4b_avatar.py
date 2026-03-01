"""Step 4b: 장면별 동적 아바타 생성

PIP 오버레이 모드에서 각 장면에 맞는 캐릭터 포즈를 생성하고,
투명 배경 PNG로 저장한다. (scene 이미지에 직접 합성하지 않음)

최종 합성은 step7_render에서 FFmpeg 시간 기반 overlay로 처리.

흐름:
  1) Gemini에 캐릭터 참조 이미지 + 장면 맥락 → 포즈 이미지 생성 (흰 배경)
  2) rembg로 배경 제거 → 투명 PNG (avatar_XXX.png)
  3) avatar_overlays 리스트 반환 (렌더링 시 시간 기반 오버레이용)
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from google import genai
from google.genai import types
from PIL import Image

from pipeline.config import (
    AVATAR_HEIGHT_RATIO,
    AVATAR_MARGIN_BOTTOM,
    GEMINI_IMAGE_MODEL,
)

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 5


def _generate_character_pose(
    client: genai.Client,
    char_ref_part: types.Part,
    scene: dict,
    image_prompt: dict,
    output_path: Path,
) -> bool:
    """Gemini 멀티모달로 장면에 맞는 캐릭터 포즈 이미지를 생성한다.

    Returns:
        True if generation succeeded, False otherwise.
    """
    visual_hint = scene.get("visual_hint", "")
    emotion = scene.get("emotion", "")
    narration = scene.get("narration", "")
    prompt_text = image_prompt.get("prompt", "")

    context_desc = f"{visual_hint}. {emotion}".strip(". ")
    if not context_desc:
        context_desc = narration[:100] if narration else prompt_text[:100]

    pose_prompt = (
        f"Generate this exact character in a dynamic pose on a SOLID PURE WHITE (#FFFFFF) background. "
        f"Pose/action: {context_desc}. "
        f"STRICT RULES: "
        f"1) Character must look EXACTLY like the reference image (same face, hair, clothing). "
        f"2) Full body must be visible from head to feet. "
        f"3) Background must be completely flat solid white with NO shadows, NO gradients, NO floor, NO objects. "
        f"4) Character should have a natural, expressive pose matching the scene context. "
        f"5) Clean sharp edges around the character silhouette. "
        f"6) NO text, NO watermarks, NO extra elements."
    )

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            logger.info(
                "장면 %d 캐릭터 포즈 생성 (시도 %d/%d)",
                scene.get("scene_id", 0), attempt, MAX_RETRIES,
            )

            contents = [
                char_ref_part,
                types.Part.from_text(text=pose_prompt),
            ]

            response = client.models.generate_content(
                model=GEMINI_IMAGE_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                ),
            )

            if (
                response.candidates
                and response.candidates[0].content
                and response.candidates[0].content.parts
            ):
                for part in response.candidates[0].content.parts:
                    if part.inline_data and part.inline_data.mime_type.startswith("image/"):
                        output_path.write_bytes(part.inline_data.data)
                        logger.info(
                            "장면 %d 포즈 이미지 저장: %s (%.1f KB)",
                            scene.get("scene_id", 0),
                            output_path.name,
                            output_path.stat().st_size / 1024,
                        )
                        return True

            logger.warning("장면 %d: 포즈 이미지 응답에 데이터 없음", scene.get("scene_id", 0))

        except Exception as e:
            logger.warning(
                "장면 %d 포즈 생성 실패 (시도 %d): %s",
                scene.get("scene_id", 0), attempt, e,
            )
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY_SECONDS)

    return False


def _remove_background(input_path: Path, output_path: Path) -> bool:
    """rembg로 이미지 배경을 제거하여 투명 PNG로 저장한다."""
    try:
        from rembg import remove

        input_data = input_path.read_bytes()
        result_data = remove(input_data)
        output_path.write_bytes(result_data)
        logger.info("배경 제거 완료: %s → %s", input_path.name, output_path.name)
        return True
    except ImportError:
        logger.error("rembg 패키지가 설치되지 않았습니다. pip install rembg 를 실행하세요.")
        return False
    except Exception as e:
        logger.error("배경 제거 실패 (%s): %s", input_path.name, e)
        return False


def _composite_on_scene(
    scene_path: Path,
    char_path: Path,
    output_path: Path,
    video_width: int,
    video_height: int,
    position: str = "bottom-center",
) -> bool:
    """투명 배경 캐릭터를 배경 이미지 위에 PIL로 합성한다."""
    try:
        bg = Image.open(scene_path).convert("RGBA")
        bg = bg.resize((video_width, video_height), Image.LANCZOS)

        char_img = Image.open(char_path).convert("RGBA")

        # 캐릭터 높이를 이미지 높이의 AVATAR_HEIGHT_RATIO 비율로 리사이즈
        target_height = int(video_height * AVATAR_HEIGHT_RATIO)
        aspect = char_img.width / char_img.height
        target_width = int(target_height * aspect)
        char_img = char_img.resize((target_width, target_height), Image.LANCZOS)

        # 위치 계산
        if position == "bottom-left":
            x = AVATAR_MARGIN_BOTTOM
        elif position == "bottom-center":
            x = (video_width - target_width) // 2
        else:  # bottom-right
            x = video_width - target_width - AVATAR_MARGIN_BOTTOM

        y = video_height - target_height - AVATAR_MARGIN_BOTTOM

        # 알파 합성
        bg.paste(char_img, (x, y), char_img)

        # RGB로 변환 후 저장 (PNG)
        bg.convert("RGB").save(str(output_path), "PNG")
        logger.info("아바타 합성 완료: %s (위치: %s)", output_path.name, position)
        return True

    except Exception as e:
        logger.error("아바타 합성 실패 (%s): %s", scene_path.name, e)
        return False


def generate_avatar_composites(
    images_result: dict,
    scenes: list[dict],
    image_prompts: list[dict],
    client: genai.Client,
    output_dir: Path,
    character_image_path: str,
    video_width: int,
    video_height: int,
    pip_position: str = "bottom-center",
) -> dict:
    """장면별 캐릭터 아바타를 생성하고 배경 이미지에 합성한다.

    Args:
        images_result: step4 결과 (generated_images 목록)
        scenes: step2 장면 목록
        image_prompts: step3 이미지 프롬프트 목록
        client: Gemini API 클라이언트
        output_dir: 이미지 출력 디렉토리
        character_image_path: 캐릭터 참조 이미지 경로
        video_width: 비디오 너비
        video_height: 비디오 높이
        pip_position: 캐릭터 위치 (bottom-left/center/right)

    Returns:
        step4b 결과 dict
    """
    logger.info("Step 4b: 장면별 아바타 합성 시작 (%d개 장면)", len(images_result["generated_images"]))

    # 캐릭터 참조 이미지 로드
    char_path = Path(character_image_path)
    if not char_path.exists():
        logger.error("캐릭터 이미지를 찾을 수 없습니다: %s", character_image_path)
        return {"step": "4b", "composited_count": 0, "status": "error"}

    image_data = char_path.read_bytes()
    mime_type = "image/png" if char_path.suffix.lower() == ".png" else "image/jpeg"
    char_ref_part = types.Part.from_bytes(data=image_data, mime_type=mime_type)

    # 장면 데이터를 scene_id로 인덱싱
    scenes_by_id = {s["scene_id"]: s for s in scenes}
    prompts_by_id = {p["scene_id"]: p for p in image_prompts}

    composited_count = 0
    failed_scenes = []
    avatar_overlays = []
    temp_dir = output_dir / "avatar_temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    for img_info in images_result["generated_images"]:
        if img_info.get("status") != "success":
            continue

        scene_id = img_info["scene_id"]
        scene = scenes_by_id.get(scene_id, {})
        prompt = prompts_by_id.get(scene_id, {})

        # 1) 포즈 이미지 생성
        pose_path = temp_dir / f"pose_{scene_id:03d}.png"
        if not _generate_character_pose(client, char_ref_part, scene, prompt, pose_path):
            logger.warning("장면 %d: 포즈 생성 실패, 스킵", scene_id)
            failed_scenes.append(scene_id)
            continue

        # rate limit 방지
        time.sleep(2)

        # 2) 배경 제거 → 투명 PNG로 별도 저장 (scene 이미지 덮어쓰기 안 함)
        avatar_path = temp_dir / f"avatar_{scene_id:03d}.png"
        if not _remove_background(pose_path, avatar_path):
            logger.warning("장면 %d: 배경 제거 실패, 스킵", scene_id)
            failed_scenes.append(scene_id)
            continue

        avatar_overlays.append({
            "scene_id": scene_id,
            "avatar_path": str(avatar_path),
            "position": pip_position,
        })
        composited_count += 1

    logger.info(
        "Step 4b 완료 — %d/%d 장면 아바타 생성 성공 (실패: %s)",
        composited_count,
        len(images_result["generated_images"]),
        failed_scenes or "없음",
    )

    return {
        "step": "4b",
        "composited_count": composited_count,
        "total_scenes": len(images_result["generated_images"]),
        "failed_scenes": failed_scenes,
        "avatar_overlays": avatar_overlays,
        "status": "success" if composited_count > 0 else "error",
    }
