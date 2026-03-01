from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

# 폰트 우선순위 (macOS/Linux/Windows 공통)
FONT_CANDIDATES = [
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",          # macOS
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",  # macOS fallback
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", # Linux
    "C:\\Windows\\Fonts\\malgun.ttf",                       # Windows
]


def _find_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """사용 가능한 한글 폰트를 찾아 반환한다."""
    for font_path in FONT_CANDIDATES:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size)
            except Exception:
                continue
    logger.warning("한글 폰트를 찾을 수 없어 기본 폰트를 사용합니다.")
    return ImageFont.load_default()


def generate_thumbnail(
    images_result: dict,
    title: str,
    output_dir: Path,
    video_width: int = 1920,
    video_height: int = 1080,
) -> dict:
    """첫 번째 장면 이미지에 제목 텍스트를 오버레이하여 썸네일을 생성한다."""
    logger.info("썸네일 생성 시작")

    # 첫 번째 성공 이미지 찾기
    first_image_path = None
    for img in images_result["generated_images"]:
        if img["status"] == "success":
            first_image_path = img["file_path"]
            break

    if not first_image_path:
        logger.warning("성공한 이미지가 없어 썸네일을 생성할 수 없습니다.")
        return {"step": 8, "thumbnail_path": None, "status": "skipped"}

    # 영상 파일이면 첫 프레임 추출
    first_path = Path(first_image_path)
    if first_path.suffix.lower() in (".mp4", ".mov", ".avi", ".webm", ".mkv"):
        frame_path = output_dir / "thumb_frame.png"
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", str(first_path), "-vframes", "1", "-q:v", "2", str(frame_path)],
            capture_output=True, text=True,
        )
        if result.returncode == 0 and frame_path.exists():
            first_image_path = str(frame_path)
            logger.info("영상에서 첫 프레임 추출: %s", frame_path.name)
        else:
            logger.warning("영상 프레임 추출 실패, 기본 썸네일로 대체")
            return {"step": 8, "thumbnail_path": None, "status": "skipped"}

    # 베이스 이미지 로드 및 리사이즈
    base_img = Image.open(first_image_path).convert("RGBA")
    base_img = base_img.resize((video_width, video_height), Image.LANCZOS)

    # 반투명 검정 오버레이 (하단 40%)
    overlay = Image.new("RGBA", (video_width, video_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    overlay_top = int(video_height * 0.55)
    draw.rectangle(
        [(0, overlay_top), (video_width, video_height)],
        fill=(0, 0, 0, 160),
    )
    base_img = Image.alpha_composite(base_img, overlay)

    # 제목 텍스트 렌더링
    draw = ImageDraw.Draw(base_img)
    font_size = max(40, video_width // 20)
    font = _find_font(font_size)

    # 텍스트 위치 계산 (하단 중앙)
    bbox = draw.textbbox((0, 0), title, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    # 텍스트가 너무 길면 줄바꿈
    max_text_width = int(video_width * 0.85)
    if text_width > max_text_width:
        # 가운데서 분할
        mid = len(title) // 2
        split_pos = title.rfind(" ", 0, mid)
        if split_pos == -1:
            split_pos = mid
        title = title[:split_pos].rstrip() + "\n" + title[split_pos:].lstrip()
        bbox = draw.textbbox((0, 0), title, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

    text_x = (video_width - text_width) // 2
    text_y = overlay_top + (video_height - overlay_top - text_height) // 2

    # 그림자 효과
    shadow_offset = max(2, font_size // 30)
    draw.text((text_x + shadow_offset, text_y + shadow_offset), title, font=font, fill=(0, 0, 0, 200))
    # 본문 텍스트
    draw.text((text_x, text_y), title, font=font, fill=(255, 255, 255, 255))

    # RGB로 변환 후 저장
    output_path = output_dir / "thumbnail.png"
    base_img.convert("RGB").save(str(output_path), "PNG")

    file_size_kb = output_path.stat().st_size / 1024
    logger.info("썸네일 저장: %s (%.1f KB)", output_path.name, file_size_kb)

    return {
        "step": 8,
        "thumbnail_path": str(output_path),
        "resolution": f"{video_width}x{video_height}",
        "title": title,
        "file_size_kb": round(file_size_kb, 1),
        "status": "success",
    }
