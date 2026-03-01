"""영상 제작 자동화 파이프라인 — CLI 진입점

사용법:
    python main.py input/script.txt
    python main.py input/script.txt --duration 60
    python main.py input/script.txt --aspect-ratio 9:16 --mood warm --style watercolor
    python main.py input/script.txt --transition fade --bgm input/bgm/calm.mp3
    python main.py input/script.txt --multi-voice --thumbnail --intro-title "AI의 미래"
    python main.py input/script.txt --ken-burns --ken-burns-mode zoom-in
    python main.py input/script.txt --sub-size 32 --sub-color "#FFD700" --sub-position top
    python main.py --generate-script "인공지능의 미래" --script-length long --script-tone storytelling
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from pipeline.config import (
    ASPECT_RATIO_MAP,
    AUDIO_DIR,
    BGM_DIR,
    BGM_VOLUME_DEFAULT,
    FINAL_DIR,
    IMAGES_DIR,
    KEN_BURNS_MODES,
    SUBTITLE_DEFAULTS,
    SUBTITLES_DIR,
    TEMP_DIR,
    TRANSITION_MAP,
    get_gemini_client,
)
from pipeline.step0_script_gen import generate_script
from pipeline.step1_script import load_and_clean
from pipeline.step2_split import split_script
from pipeline.step3_image_prompt import generate_image_prompts
from pipeline.step4_image_gen import generate_images
from pipeline.step5_tts import generate_tts
from pipeline.step6_subtitle import generate_subtitles
from pipeline.step7_render import render_video
from pipeline.step8_thumbnail import generate_thumbnail

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("pipeline")


def _resolve_bgm_path(bgm: str, mood: str) -> str | None:
    """BGM 경로를 확인한다. 'auto'이면 mood 기반 자동 선택."""
    if bgm == "auto":
        # input/bgm/{mood}.mp3 에서 자동 탐색
        bgm_file = BGM_DIR / f"{mood}.mp3"
        if bgm_file.exists():
            logger.info("BGM 자동 선택: %s", bgm_file)
            return str(bgm_file)
        # fallback: 디렉토리 내 아무 파일
        if BGM_DIR.exists():
            for f in BGM_DIR.glob("*.mp3"):
                logger.info("BGM 자동 선택 (fallback): %s", f)
                return str(f)
        logger.warning("BGM auto 모드이지만 input/bgm/ 디렉토리에 파일이 없습니다.")
        return None
    else:
        if Path(bgm).exists():
            return bgm
        logger.warning("BGM 파일을 찾을 수 없습니다: %s", bgm)
        return None


def run_pipeline(
    script_path: str,
    target_duration: int = 0,
    aspect_ratio: str = "16:9",
    mood: str = "cinematic",
    speed: float = 0.0,
    style: str = "photorealistic",
    character: str | None = None,
    transition: str = "none",
    transition_duration: float = 0.5,
    bgm: str | None = None,
    bgm_volume: float = BGM_VOLUME_DEFAULT,
    thumbnail: bool = False,
    multi_voice: bool = False,
    intro_title: str | None = None,
    outro_text: str | None = None,
    ken_burns: bool = False,
    ken_burns_mode: str = "random",
    subtitle_style: dict | None = None,
) -> dict:
    """8+1단계 파이프라인을 순차 실행한다."""
    pipeline_start = time.time()
    results = {}

    # 해상도 계산
    video_width, video_height = ASPECT_RATIO_MAP.get(aspect_ratio, (1920, 1080))

    if target_duration > 0:
        logger.info("목표 영상 길이: %d초 (%.1f분)", target_duration, target_duration / 60)
    logger.info(
        "옵션: aspect_ratio=%s (%dx%d), mood=%s, style=%s, speed=%s, character=%s, "
        "transition=%s (%.1fs), bgm=%s, multi_voice=%s, intro=%s, outro=%s, "
        "ken_burns=%s, subtitle_style=%s",
        aspect_ratio, video_width, video_height, mood, style,
        speed if speed > 0 else "auto", character or "없음",
        transition, transition_duration,
        bgm or "없음", multi_voice,
        intro_title or "없음", outro_text or "없음",
        ken_burns_mode if ken_burns else "off",
        subtitle_style or "기본값",
    )

    # Step 1: 대본 입력 & 정규화
    logger.info("=" * 60)
    logger.info("Step 1: 대본 입력 & 정규화")
    logger.info("=" * 60)
    step1 = load_and_clean(script_path)
    results["step1"] = step1
    logger.info("Step 1 완료\n")

    # Gemini 클라이언트 초기화
    client = get_gemini_client()

    # Step 2: 대본 분할
    logger.info("=" * 60)
    logger.info("Step 2: 대본 분할 (Gemini)")
    logger.info("=" * 60)
    step2 = split_script(step1["cleaned_script"], client, target_duration=target_duration)
    results["step2"] = step2
    logger.info("Step 2 완료 — %d개 장면\n", step2["total_scenes"])

    # Step 3: 이미지 프롬프트 생성
    logger.info("=" * 60)
    logger.info("Step 3: 이미지 프롬프트 생성 (Gemini)")
    logger.info("=" * 60)
    step3 = generate_image_prompts(
        step2["scenes"], client,
        mood=mood,
        style=style,
        aspect_ratio=aspect_ratio,
        character_path=character,
    )
    results["step3"] = step3
    logger.info("Step 3 완료 — %d개 프롬프트\n", len(step3["image_prompts"]))

    # Step 4: 이미지 생성
    logger.info("=" * 60)
    logger.info("Step 4: 이미지 생성 (Gemini)")
    logger.info("=" * 60)
    step4 = generate_images(
        step3["image_prompts"], client, IMAGES_DIR,
        character_image_path=character,
    )
    results["step4"] = step4
    success_count = sum(1 for img in step4["generated_images"] if img["status"] == "success")
    logger.info("Step 4 완료 — %d/%d 성공\n", success_count, len(step4["generated_images"]))

    # Step 5: TTS 음성 생성
    logger.info("=" * 60)
    logger.info("Step 5: TTS 음성 생성 (Google Cloud TTS)")
    logger.info("=" * 60)
    speaking_rate = 0.0
    if speed > 0:
        speaking_rate = speed
        logger.info("발화 속도 수동 지정: %.2f", speaking_rate)
    elif target_duration > 0:
        estimated = step1["metadata"]["estimated_duration_seconds"]
        if estimated > 0:
            speaking_rate = round(estimated / target_duration, 2)
            speaking_rate = max(0.5, min(2.0, speaking_rate))
            logger.info("발화 속도 자동 조정: %.2f (예상 %.1f초 → 목표 %d초)", speaking_rate, estimated, target_duration)

    step5 = generate_tts(
        step2["scenes"], AUDIO_DIR,
        speaking_rate=speaking_rate,
        multi_voice=multi_voice,
        gemini_client=client if multi_voice else None,
    )
    results["step5"] = step5
    logger.info("Step 5 완료 — 총 %d ms\n", step5["total_duration_ms"])

    # Step 6: 자막 생성
    logger.info("=" * 60)
    logger.info("Step 6: 자막 생성 (SRT)")
    logger.info("=" * 60)
    step6 = generate_subtitles(step5, SUBTITLES_DIR)
    results["step6"] = step6
    logger.info("Step 6 완료 — %d개 항목\n", step6["total_entries"])

    # BGM 경로 확인
    resolved_bgm = None
    if bgm:
        resolved_bgm = _resolve_bgm_path(bgm, mood)

    # Step 7: MP4 렌더링
    logger.info("=" * 60)
    logger.info("Step 7: MP4 렌더링 (FFmpeg)")
    logger.info("=" * 60)
    xfade_transition = TRANSITION_MAP.get(transition)
    step7 = render_video(
        step4, step5, step6, TEMP_DIR, FINAL_DIR,
        video_width=video_width,
        video_height=video_height,
        transition=xfade_transition,
        transition_duration=transition_duration,
        bgm_path=resolved_bgm,
        bgm_volume=bgm_volume,
        intro_title=intro_title,
        outro_text=outro_text,
        ken_burns=ken_burns,
        ken_burns_mode=ken_burns_mode,
        subtitle_style=subtitle_style,
    )
    results["step7"] = step7
    logger.info("Step 7 완료\n")

    # Step 8: 썸네일 생성 (옵션)
    if thumbnail:
        logger.info("=" * 60)
        logger.info("Step 8: 썸네일 생성 (Pillow)")
        logger.info("=" * 60)
        thumb_title = intro_title or step1["cleaned_script"].split("\n")[0][:50]
        step8 = generate_thumbnail(
            step4, thumb_title, FINAL_DIR,
            video_width=video_width,
            video_height=video_height,
        )
        results["step8"] = step8
        logger.info("Step 8 완료\n")

    # 최종 요약
    total_time = time.time() - pipeline_start
    logger.info("=" * 60)
    logger.info("파이프라인 실행 완료")
    logger.info("=" * 60)
    logger.info("총 실행 시간: %.1f초", total_time)
    logger.info("총 장면 수: %d", step2["total_scenes"])
    logger.info("총 영상 길이: %.1f초", step7["duration_seconds"])
    logger.info("출력 파일: %s", step7["output_file"])
    logger.info("파일 크기: %.1f MB", step7["file_size_mb"])

    return results


def main():
    parser = argparse.ArgumentParser(
        description="영상 제작 자동화 파이프라인",
        epilog="예시: python main.py input/script.txt --transition fade --bgm auto --thumbnail",
    )
    parser.add_argument("script", nargs="?", default=None, help="대본 텍스트 파일 경로 (--generate-script 사용 시 불필요)")
    parser.add_argument("--duration", "-d", type=int, default=0,
                        help="목표 영상 길이(초). 미지정 시 자동.")
    parser.add_argument("--aspect-ratio",
                        choices=["16:9", "9:16", "1:1", "4:3"], default="16:9",
                        help="화면 비율 (기본: 16:9)")
    parser.add_argument("--mood",
                        choices=["bright", "dark", "warm", "cold", "cinematic", "dreamy"],
                        default="cinematic", help="영상 분위기 (기본: cinematic)")
    parser.add_argument("--speed", type=float, default=0.0,
                        help="음성 속도 0.5~2.0 (기본: 자동)")
    parser.add_argument("--style",
                        choices=["photorealistic", "watercolor", "anime", "3d-render", "oil-painting", "pixel-art"],
                        default="photorealistic", help="이미지 화풍 (기본: photorealistic)")
    parser.add_argument("--character", default=None,
                        help="캐릭터 참조 이미지 파일 경로")
    parser.add_argument("--transition",
                        choices=["none", "fade", "dissolve", "slide-left", "slide-right", "wipe-left", "wipe-right"],
                        default="none", help="장면 전환 효과 (기본: none)")
    parser.add_argument("--transition-duration", type=float, default=0.5,
                        help="전환 효과 시간(초) 0.3~2.0 (기본: 0.5)")
    # 새 옵션: BGM
    parser.add_argument("--bgm", default=None,
                        help="BGM 파일 경로 또는 'auto' (mood 기반 자동 선택). 무료 상업용 음원만 사용 권장.")
    parser.add_argument("--bgm-volume", type=float, default=BGM_VOLUME_DEFAULT,
                        help=f"BGM 볼륨 0.0~1.0 (기본: {BGM_VOLUME_DEFAULT})")
    # 새 옵션: 썸네일
    parser.add_argument("--thumbnail", action="store_true",
                        help="썸네일 자동 생성")
    # 새 옵션: 멀티 음성
    parser.add_argument("--multi-voice", action="store_true",
                        help="장면별 다른 TTS 음성 자동 배정 (Gemini 역할 분석)")
    # 새 옵션: 인트로/아웃트로
    parser.add_argument("--intro-title", default=None,
                        help="인트로 타이틀 텍스트 (예: '영상 제목')")
    parser.add_argument("--outro-text", default=None,
                        help="아웃트로 엔딩 텍스트 (예: '시청해 주셔서 감사합니다')")
    # Ken Burns 효과
    parser.add_argument("--ken-burns", action="store_true",
                        help="Ken Burns 효과 활성화 (정적 이미지에 줌/패닝 모션)")
    parser.add_argument("--ken-burns-mode",
                        choices=["zoom-in", "zoom-out", "pan-left", "pan-right", "random"],
                        default="random", help="Ken Burns 모드 (기본: random)")
    # 자막 스타일링
    parser.add_argument("--sub-font", default=SUBTITLE_DEFAULTS["font"],
                        help=f"자막 폰트명 (기본: {SUBTITLE_DEFAULTS['font']})")
    parser.add_argument("--sub-size", type=int, default=SUBTITLE_DEFAULTS["size"],
                        help=f"자막 크기 (기본: {SUBTITLE_DEFAULTS['size']})")
    parser.add_argument("--sub-color", default=SUBTITLE_DEFAULTS["color"],
                        help=f"자막 색상 hex (기본: {SUBTITLE_DEFAULTS['color']})")
    parser.add_argument("--sub-position",
                        choices=["bottom", "top", "center"],
                        default=SUBTITLE_DEFAULTS["position"],
                        help=f"자막 위치 (기본: {SUBTITLE_DEFAULTS['position']})")
    parser.add_argument("--sub-bg", default=SUBTITLE_DEFAULTS["bg_color"],
                        help=f"자막 배경색 hex+투명도 (기본: {SUBTITLE_DEFAULTS['bg_color']})")
    # AI 대본 생성
    parser.add_argument("--generate-script", default=None, metavar="TOPIC",
                        help="키워드/주제로 대본 자동 생성 (사용 시 script 인자 불필요)")
    parser.add_argument("--script-length",
                        choices=["short", "medium", "long"],
                        default="medium", help="생성 대본 길이 (기본: medium)")
    parser.add_argument("--script-tone",
                        choices=["formal", "casual", "storytelling"],
                        default="storytelling", help="생성 대본 톤 (기본: storytelling)")

    args = parser.parse_args()

    # 검증
    if not args.script and not args.generate_script:
        parser.error("대본 파일 경로(script) 또는 --generate-script 옵션이 필요합니다.")
    if args.speed != 0.0 and not (0.5 <= args.speed <= 2.0):
        parser.error("--speed는 0.5~2.0 범위여야 합니다.")
    if args.transition != "none" and not (0.3 <= args.transition_duration <= 2.0):
        parser.error("--transition-duration은 0.3~2.0 범위여야 합니다.")
    if args.bgm_volume < 0.0 or args.bgm_volume > 1.0:
        parser.error("--bgm-volume은 0.0~1.0 범위여야 합니다.")
    if args.character:
        if not Path(args.character).exists():
            parser.error(f"캐릭터 이미지 파일을 찾을 수 없습니다: {args.character}")

    # Step 0: AI 대본 생성 (옵션)
    script_path = args.script
    if args.generate_script:
        logger.info("=" * 60)
        logger.info("Step 0: AI 대본 생성 (Gemini)")
        logger.info("=" * 60)
        client = get_gemini_client()
        step0 = generate_script(
            topic=args.generate_script,
            client=client,
            length=args.script_length,
            tone=args.script_tone,
        )
        script_path = step0["script_path"]
        logger.info("Step 0 완료 — %d자 생성, 파일: %s\n", step0["char_count"], script_path)

    # 자막 스타일 구성
    subtitle_style = {
        "font": args.sub_font,
        "size": args.sub_size,
        "color": args.sub_color,
        "position": args.sub_position,
        "bg_color": args.sub_bg,
    }

    try:
        results = run_pipeline(
            script_path,
            target_duration=args.duration,
            aspect_ratio=args.aspect_ratio,
            mood=args.mood,
            speed=args.speed,
            style=args.style,
            character=args.character,
            transition=args.transition,
            transition_duration=args.transition_duration,
            bgm=args.bgm,
            bgm_volume=args.bgm_volume,
            thumbnail=args.thumbnail,
            multi_voice=args.multi_voice,
            intro_title=args.intro_title,
            outro_text=args.outro_text,
            ken_burns=args.ken_burns,
            ken_burns_mode=args.ken_burns_mode,
            subtitle_style=subtitle_style,
        )
        result_path = FINAL_DIR / "pipeline_result.json"
        result_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("결과 저장: %s", result_path)
    except FileNotFoundError as e:
        logger.error("파일을 찾을 수 없습니다: %s", e)
        sys.exit(1)
    except ValueError as e:
        logger.error("설정 오류: %s", e)
        sys.exit(1)
    except Exception as e:
        logger.error("파이프라인 실행 중 오류 발생: %s", e, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
