from __future__ import annotations

import logging
import random
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pipeline.config import (
    VIDEO_CRF,
    VIDEO_FPS,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    SILENCE_BETWEEN_SCENES_MS,
    BGM_FADE_OUT_SECONDS,
    INTRO_DURATION_SECONDS,
    OUTRO_DURATION_SECONDS,
    KEN_BURNS_ZOOM_RATIO,
    KEN_BURNS_MODES,
    SUBTITLE_DEFAULTS,
    SUBTITLE_POSITION_MAP,
    PIP_SIZE_RATIO,
    PIP_MARGIN,
    PIP_MARGIN_TOP,
    PIP_POSITION_MAP,
    AVATAR_HEIGHT_RATIO,
    AVATAR_WIDTH_RATIO,
    AVATAR_MARGIN_BOTTOM,
)

logger = logging.getLogger(__name__)

FONT_CANDIDATES = [
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "C:\\Windows\\Fonts\\malgun.ttf",
]


def _find_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for font_path in FONT_CANDIDATES:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _run_ffmpeg(args: list[str], description: str) -> None:
    """FFmpeg 명령을 실행하고 오류 시 예외를 발생시킨다."""
    cmd = ["ffmpeg", "-y"] + args
    logger.debug("FFmpeg 실행: %s", " ".join(cmd))
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error("FFmpeg 실패 (%s): %s", description, result.stderr[-500:] if result.stderr else "")
        raise RuntimeError(f"FFmpeg 실패 ({description}): returncode={result.returncode}")


def _build_kenburns_filter(
    mode: str,
    duration_sec: float,
    fps: int,
    width: int,
    height: int,
) -> str:
    """Ken Burns 효과를 위한 FFmpeg zoompan 필터 문자열을 생성한다."""
    frames = int(duration_sec * fps)
    ratio = KEN_BURNS_ZOOM_RATIO

    if mode == "zoom-in":
        return (
            f"zoompan=z='1.0+{(ratio - 1) / frames:.6f}*on'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps={fps}"
        )
    elif mode == "zoom-out":
        return (
            f"zoompan=z='{ratio}-{(ratio - 1) / frames:.6f}*on'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps={fps}"
        )
    elif mode == "pan-left":
        return (
            f"zoompan=z={ratio}"
            f":x='iw*{ratio - 1:.2f}*(1-on/{frames})'"
            f":y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps={fps}"
        )
    elif mode == "pan-right":
        return (
            f"zoompan=z={ratio}"
            f":x='iw*{ratio - 1:.2f}*on/{frames}'"
            f":y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={width}x{height}:fps={fps}"
        )
    else:
        # fallback to zoom-in
        return _build_kenburns_filter("zoom-in", duration_sec, fps, width, height)


def _hex_to_ass_color(hex_str: str) -> str:
    """HEX 색상을 ASS 포맷으로 변환한다. #RRGGBB → &H00BBGGRR&, #RRGGBBAA → &HAABBGGRR&"""
    hex_str = hex_str.lstrip("#")
    if len(hex_str) == 6:
        r, g, b = hex_str[0:2], hex_str[2:4], hex_str[4:6]
        return f"&H00{b}{g}{r}&"
    elif len(hex_str) == 8:
        r, g, b, a = hex_str[0:2], hex_str[2:4], hex_str[4:6], hex_str[6:8]
        return f"&H{a}{b}{g}{r}&"
    return "&H00FFFFFF&"


def _build_xfade_filter(
    clip_durations: list[float],
    transition: str,
    transition_duration: float,
) -> str:
    """N개 클립에 대한 xfade 필터 체인 문자열을 생성한다."""
    offsets = []
    cumulative = 0.0
    for dur in clip_durations[:-1]:
        cumulative += dur - transition_duration
        offsets.append(round(cumulative, 3))

    filters = []
    num_transitions = len(clip_durations) - 1

    for i in range(num_transitions):
        if i == 0:
            input_label = "[0][1]"
        else:
            input_label = f"[v{i-1}][{i+1}]"

        if i == num_transitions - 1:
            output_label = "[vout]"
        else:
            output_label = f"[v{i}]"

        filters.append(
            f"{input_label}xfade=transition={transition}"
            f":duration={transition_duration}:offset={offsets[i]}{output_label}"
        )

    return ";".join(filters)


def _generate_title_card(
    text: str,
    output_path: Path,
    width: int,
    height: int,
) -> None:
    """검정 배경에 흰색 텍스트로 타이틀 카드 이미지를 생성한다."""
    img = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_size = max(48, width // 16)
    font = _find_font(font_size)

    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    # 텍스트가 너무 길면 줄바꿈
    max_text_width = int(width * 0.8)
    if text_width > max_text_width:
        mid = len(text) // 2
        split_pos = text.rfind(" ", 0, mid)
        if split_pos == -1:
            split_pos = mid
        text = text[:split_pos].rstrip() + "\n" + text[split_pos:].lstrip()
        bbox = draw.textbbox((0, 0), text, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]

    x = (width - text_width) // 2
    y = (height - text_height) // 2
    draw.text((x, y), text, font=font, fill=(255, 255, 255))
    img.save(str(output_path), "PNG")


def _overlay_pip(
    video_path: Path,
    character_image_path: str,
    output_path: Path,
    video_width: int,
    video_height: int,
    pip_position: str = "bottom-right",
) -> None:
    """캐릭터 이미지를 PIP 오버레이로 비디오 위에 합성한다."""
    pip_w = int(video_width * PIP_SIZE_RATIO)
    margin = PIP_MARGIN
    margin_top = PIP_MARGIN_TOP

    pos = PIP_POSITION_MAP.get(pip_position, "bottom-right")
    is_top = pos.startswith("top")

    if "left" in pos:
        x = str(margin)
    elif "center" in pos:
        x = f"(W-{pip_w})/2"
    else:  # right
        x = f"W-{pip_w}-{margin}"

    y = str(margin_top) if is_top else f"H-h-{margin}"

    filter_complex = (
        f"[1]scale={pip_w}:-1[pip];"
        f"[0][pip]overlay={x}:{y}"
    )

    _run_ffmpeg(
        [
            "-i", str(video_path),
            "-i", character_image_path,
            "-filter_complex", filter_complex,
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", str(VIDEO_CRF),
            "-c:a", "copy",
            str(output_path),
        ],
        description=f"PIP 오버레이 ({pip_position})",
    )
    logger.info("PIP 오버레이 완료: %s (위치: %s, 크기: %dpx)", output_path.name, pip_position, pip_w)


def _calculate_scene_timing_map(
    clip_durations: list[float],
    clip_scene_ids: list[int],
    transition: str | None,
    transition_duration: float,
    intro_duration: float = 0.0,
) -> dict[int, tuple[float, float]]:
    """전환 효과를 고려하여 scene_id → (시작, 종료) 시간 매핑을 생성한다.

    Returns:
        {scene_id: (start_sec, end_sec), ...}
    """
    timing_map = {}
    current_time = intro_duration

    for i, (dur, scene_id) in enumerate(zip(clip_durations, clip_scene_ids)):
        start = current_time
        end = start + dur
        timing_map[scene_id] = (round(start, 3), round(end, 3))

        if transition is not None and i < len(clip_durations) - 1:
            current_time = end - transition_duration
        else:
            current_time = end

    return timing_map


def _overlay_avatars_timed(
    video_path: Path,
    avatar_overlays: list[dict],
    scene_timing_map: dict[int, tuple[float, float]],
    output_path: Path,
    video_width: int,
    video_height: int,
) -> None:
    """시간 기반 FFmpeg overlay로 장면별 아바타를 합성한다.

    각 아바타는 해당 장면의 시간 범위 내에서만 표시되며,
    미세한 상하 움직임 애니메이션이 적용된다.
    """
    if not avatar_overlays:
        return

    # 유효한 오버레이만 필터 (타이밍 매핑에 존재하는 것)
    valid_overlays = [ov for ov in avatar_overlays if ov["scene_id"] in scene_timing_map]
    if not valid_overlays:
        logger.warning("유효한 아바타 오버레이가 없습니다.")
        return

    target_width = int(video_width * AVATAR_WIDTH_RATIO)
    target_height = int(video_height * AVATAR_HEIGHT_RATIO)
    margin = AVATAR_MARGIN_BOTTOM
    margin_top = PIP_MARGIN_TOP

    inputs = ["-i", str(video_path)]
    for ov in valid_overlays:
        inputs.extend(["-i", ov["avatar_path"]])

    filter_parts = []
    prev_label = "0"

    for idx, ov in enumerate(valid_overlays):
        input_idx = idx + 1
        scene_id = ov["scene_id"]
        position = ov.get("position", "bottom-center")
        start_t, end_t = scene_timing_map[scene_id]
        is_top = position.startswith("top")

        # X 좌표 계산
        if "left" in position:
            x_expr = str(margin)
        elif "center" in position:
            x_expr = "(W-w)/2"
        else:  # right
            x_expr = f"W-w-{margin}"

        # Y 좌표 + 자연스러운 호흡 애니메이션 (3px 상하 움직임, 2초 주기)
        if is_top:
            y_expr = f"{margin_top}+3*sin(2*PI*t/2)"
        else:
            y_expr = f"H-h-{margin}+3*sin(2*PI*t/2)"

        # 고정 바운딩 박스 스케일 (모든 캐릭터 동일 크기)
        # force_original_aspect_ratio=decrease: 비율 유지하며 박스 안에 맞춤
        # pad: 투명 배경으로 정확한 크기 패딩
        filter_parts.append(
            f"[{input_idx}]scale={target_width}:{target_height}"
            f":force_original_aspect_ratio=decrease:flags=lanczos,"
            f"format=rgba,"
            f"pad={target_width}:{target_height}:(ow-iw)/2:(oh-ih)/2"
            f":color=black@0[c{idx}]"
        )

        # 오버레이
        if idx == len(valid_overlays) - 1:
            out_label = "[vout]"
        else:
            out_label = f"[v{idx}]"

        filter_parts.append(
            f"[{prev_label}][c{idx}]overlay={x_expr}:'{y_expr}'"
            f":enable='between(t,{start_t},{end_t})'{out_label}"
        )

        prev_label = f"v{idx}"

    filter_str = ";".join(filter_parts)

    _run_ffmpeg(
        inputs + [
            "-filter_complex", filter_str,
            "-map", "[vout]",
            "-map", "0:a",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", str(VIDEO_CRF),
            "-c:a", "copy",
            str(output_path),
        ],
        description="시간 기반 아바타 오버레이",
    )
    logger.info("시간 기반 아바타 오버레이 완료: %s (%d개 아바타)", output_path.name, len(valid_overlays))


def _mix_bgm(
    narration_path: str,
    bgm_path: str,
    output_path: Path,
    bgm_volume: float,
    fade_out_seconds: float,
) -> None:
    """내레이션과 BGM을 믹싱한다. BGM은 루프 + 페이드아웃 적용."""
    _run_ffmpeg(
        [
            "-i", narration_path,
            "-stream_loop", "-1",
            "-i", bgm_path,
            "-filter_complex",
            (
                f"[1]volume={bgm_volume},"
                f"afade=t=out:st=0:d={fade_out_seconds}[bgm];"
                f"[0][bgm]amix=inputs=2:duration=first:dropout_transition=2"
            ),
            "-c:a", "mp3",
            str(output_path),
        ],
        description="BGM 믹싱",
    )
    logger.info("BGM 믹싱 완료: %s (볼륨: %.2f)", output_path.name, bgm_volume)


def render_video(
    images_result: dict,
    tts_result: dict,
    subtitle_result: dict,
    temp_dir: Path,
    final_dir: Path,
    video_width: int = VIDEO_WIDTH,
    video_height: int = VIDEO_HEIGHT,
    transition: str | None = None,
    transition_duration: float = 0.5,
    bgm_path: str | None = None,
    bgm_volume: float = 0.15,
    intro_title: str | None = None,
    outro_text: str | None = None,
    ken_burns: bool = False,
    ken_burns_mode: str = "random",
    subtitle_style: dict | None = None,
    character_image_path: str | None = None,
    character_mode: str = "integrated",
    pip_position: str = "bottom-right",
    avatar_overlays: list[dict] | None = None,
) -> dict:
    """이미지, TTS, 자막을 합성해 최종 MP4를 렌더링한다."""
    logger.info(
        "MP4 렌더링 시작 (해상도: %dx%d, 전환: %s, Ken Burns: %s)",
        video_width, video_height, transition or "none",
        ken_burns_mode if ken_burns else "off",
    )
    start_time = time.time()

    audio_segments = tts_result["audio_segments"]
    generated_images = images_result["generated_images"]
    subtitle_file = subtitle_result["subtitle_file"]

    # 실패한 이미지 필터링 — 성공한 장면만 렌더링
    valid_scene_ids = {
        img["scene_id"]
        for img in generated_images
        if img.get("status", "success") == "success" and Path(img["file_path"]).exists()
    }
    if len(valid_scene_ids) < len(generated_images):
        failed_count = len(generated_images) - len(valid_scene_ids)
        logger.warning("이미지 생성 실패 %d개 장면 제외, %d개 장면으로 렌더링", failed_count, len(valid_scene_ids))

    generated_images = [img for img in generated_images if img["scene_id"] in valid_scene_ids]
    audio_segments = [seg for seg in audio_segments if seg["scene_id"] in valid_scene_ids]

    if not generated_images:
        raise RuntimeError("렌더링할 유효한 이미지가 없습니다. 이미지 생성을 확인하세요.")

    # 1. 장면별 이미지 → 개별 mp4 클립
    clip_paths = []
    clip_durations = []
    clip_scene_ids = []  # 클립 순서대로 scene_id 추적 (타이밍 매핑용)

    for img_info, audio_info in zip(generated_images, audio_segments):
        scene_id = img_info["scene_id"]
        media_path = img_info["file_path"]
        media_type = img_info.get("media_type", "image")
        duration_sec = audio_info["duration_ms"] / 1000.0
        silence_sec = audio_info.get("silence_after_ms", SILENCE_BETWEEN_SCENES_MS) / 1000.0
        total_duration = duration_sec + silence_sec

        clip_path = temp_dir / f"clip_{scene_id:03d}.mp4"
        clip_paths.append(clip_path)
        clip_durations.append(total_duration)
        clip_scene_ids.append(scene_id)

        scale_filter = (
            f"scale={video_width}:{video_height}"
            f":force_original_aspect_ratio=decrease,"
            f"pad={video_width}:{video_height}:(ow-iw)/2:(oh-ih)/2,"
            f"format=yuv420p"
        )

        if media_type == "video":
            # Pexels 스톡 영상: 트리밍 + 스케일링
            _run_ffmpeg(
                [
                    "-i", str(media_path),
                    "-t", f"{total_duration:.3f}",
                    "-vf", scale_filter,
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(clip_path),
                ],
                description=f"장면 {scene_id} 영상 클립 생성",
            )
            logger.info("영상 클립 생성: %s (%.1f초)", clip_path.name, total_duration)
        elif ken_burns:
            # Ken Burns 모드 결정
            if ken_burns_mode == "random":
                kb_mode = random.choice(KEN_BURNS_MODES)
            else:
                kb_mode = ken_burns_mode

            kb_filter = _build_kenburns_filter(kb_mode, total_duration, VIDEO_FPS, video_width, video_height)
            # 이미지 비율 보정: 원본 비율 유지하며 target 해상도에 맞게 스케일 + 크롭
            pre_scale = (
                f"scale={video_width}:{video_height}"
                f":force_original_aspect_ratio=increase,"
                f"crop={video_width}:{video_height}"
            )
            vf = f"{pre_scale},{kb_filter},format=yuv420p"

            _run_ffmpeg(
                [
                    "-i", str(media_path),
                    "-vf", vf,
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(clip_path),
                ],
                description=f"장면 {scene_id} 클립 생성 (Ken Burns: {kb_mode})",
            )
            logger.info("클립 생성: %s (%.1f초, Ken Burns: %s)", clip_path.name, total_duration, kb_mode)
        else:
            _run_ffmpeg(
                [
                    "-loop", "1",
                    "-i", str(media_path),
                    "-t", f"{total_duration:.3f}",
                    "-vf", scale_filter,
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(clip_path),
                ],
                description=f"장면 {scene_id} 클립 생성",
            )
            logger.info("클립 생성: %s (%.1f초)", clip_path.name, total_duration)

    # 마지막 클립: transition 없을 때만 무음 제거하여 재생성
    if transition is None:
        last_img = generated_images[-1]
        last_audio = audio_segments[-1]
        last_clip = clip_paths[-1]
        last_duration = last_audio["duration_ms"] / 1000.0
        last_media_type = last_img.get("media_type", "image")
        clip_durations[-1] = last_duration

        last_scale_filter = (
            f"scale={video_width}:{video_height}"
            f":force_original_aspect_ratio=decrease,"
            f"pad={video_width}:{video_height}:(ow-iw)/2:(oh-ih)/2,"
            f"format=yuv420p"
        )

        if last_media_type == "video":
            _run_ffmpeg(
                [
                    "-i", str(last_img["file_path"]),
                    "-t", f"{last_duration:.3f}",
                    "-vf", last_scale_filter,
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(last_clip),
                ],
                description="마지막 장면 영상 클립 재생성",
            )
        elif ken_burns:
            if ken_burns_mode == "random":
                kb_mode = random.choice(KEN_BURNS_MODES)
            else:
                kb_mode = ken_burns_mode
            kb_filter = _build_kenburns_filter(kb_mode, last_duration, VIDEO_FPS, video_width, video_height)
            pre_scale = (
                f"scale={video_width}:{video_height}"
                f":force_original_aspect_ratio=increase,"
                f"crop={video_width}:{video_height}"
            )
            vf = f"{pre_scale},{kb_filter},format=yuv420p"
            _run_ffmpeg(
                [
                    "-i", str(last_img["file_path"]),
                    "-vf", vf,
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(last_clip),
                ],
                description="마지막 장면 클립 재생성 (Ken Burns)",
            )
        else:
            _run_ffmpeg(
                [
                    "-loop", "1",
                    "-i", str(last_img["file_path"]),
                    "-t", f"{last_duration:.3f}",
                    "-vf", last_scale_filter,
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(last_clip),
                ],
                description="마지막 장면 클립 재생성",
            )

    # 1.5. 인트로/아웃트로 클립 생성
    intro_clip = None
    if intro_title:
        intro_img_path = temp_dir / "intro_card.png"
        _generate_title_card(intro_title, intro_img_path, video_width, video_height)
        intro_clip = temp_dir / "intro_clip.mp4"
        _run_ffmpeg(
            [
                "-loop", "1",
                "-i", str(intro_img_path),
                "-t", str(INTRO_DURATION_SECONDS),
                "-vf", f"fade=t=in:st=0:d=1,fade=t=out:st={INTRO_DURATION_SECONDS - 1}:d=1,format=yuv420p",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", str(VIDEO_CRF),
                "-r", str(VIDEO_FPS),
                "-an",
                str(intro_clip),
            ],
            description="인트로 클립 생성",
        )
        logger.info("인트로 클립 생성 완료 (%.1f초)", INTRO_DURATION_SECONDS)

    outro_clip = None
    if outro_text:
        outro_img_path = temp_dir / "outro_card.png"
        _generate_title_card(outro_text, outro_img_path, video_width, video_height)
        outro_clip = temp_dir / "outro_clip.mp4"
        _run_ffmpeg(
            [
                "-loop", "1",
                "-i", str(outro_img_path),
                "-t", str(OUTRO_DURATION_SECONDS),
                "-vf", f"fade=t=in:st=0:d=1,fade=t=out:st={OUTRO_DURATION_SECONDS - 1}:d=1,format=yuv420p",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", str(VIDEO_CRF),
                "-r", str(VIDEO_FPS),
                "-an",
                str(outro_clip),
            ],
            description="아웃트로 클립 생성",
        )
        logger.info("아웃트로 클립 생성 완료 (%.1f초)", OUTRO_DURATION_SECONDS)

    # 2. 클립 합성
    video_no_audio = temp_dir / "video_no_audio.mp4"

    if transition is None:
        # concat demuxer: 인트로 + 본편 + 아웃트로
        all_clips = []
        if intro_clip:
            all_clips.append(intro_clip)
        all_clips.extend(clip_paths)
        if outro_clip:
            all_clips.append(outro_clip)

        concat_list_path = temp_dir / "concat_list.txt"
        concat_content = "\n".join(f"file '{clip.resolve()}'" for clip in all_clips)
        concat_list_path.write_text(concat_content, encoding="utf-8")

        _run_ffmpeg(
            [
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_list_path),
                "-c", "copy",
                str(video_no_audio),
            ],
            description="클립 연결 (concat)",
        )
        logger.info("클립 연결 완료 (concat): %s", video_no_audio.name)
    else:
        # xfade 필터 체이닝 (본편만)
        if len(clip_paths) == 1:
            _run_ffmpeg(
                ["-i", str(clip_paths[0]), "-c", "copy", str(video_no_audio)],
                description="단일 클립 복사",
            )
        else:
            filter_str = _build_xfade_filter(clip_durations, transition, transition_duration)
            inputs = []
            for clip in clip_paths:
                inputs.extend(["-i", str(clip)])
            _run_ffmpeg(
                inputs + [
                    "-filter_complex", filter_str,
                    "-map", "[vout]",
                    "-c:v", "libx264",
                    "-preset", "medium",
                    "-crf", str(VIDEO_CRF),
                    "-r", str(VIDEO_FPS),
                    "-an",
                    str(video_no_audio),
                ],
                description="xfade 전환 효과 합성",
            )
        logger.info("클립 연결 완료 (xfade %s): %s", transition, video_no_audio.name)

        # xfade 후 인트로/아웃트로 concat
        if intro_clip or outro_clip:
            all_clips = []
            if intro_clip:
                all_clips.append(intro_clip)
            all_clips.append(video_no_audio)
            if outro_clip:
                all_clips.append(outro_clip)

            concat_list_path = temp_dir / "concat_list_final.txt"
            concat_content = "\n".join(f"file '{clip.resolve()}'" for clip in all_clips)
            concat_list_path.write_text(concat_content, encoding="utf-8")

            video_with_intro_outro = temp_dir / "video_with_intro_outro.mp4"
            _run_ffmpeg(
                [
                    "-f", "concat",
                    "-safe", "0",
                    "-i", str(concat_list_path),
                    "-c", "copy",
                    str(video_with_intro_outro),
                ],
                description="인트로/아웃트로 연결",
            )
            video_no_audio = video_with_intro_outro

    # 3. BGM 믹싱 (있으면)
    full_audio = tts_result["total_audio_path"]
    actual_audio = full_audio

    if bgm_path and Path(bgm_path).exists():
        mixed_audio_path = temp_dir / "mixed_audio.mp3"
        _mix_bgm(full_audio, bgm_path, mixed_audio_path, bgm_volume, BGM_FADE_OUT_SECONDS)
        actual_audio = str(mixed_audio_path)

    # 4. 오디오 합성
    video_with_audio = temp_dir / "video_with_audio.mp4"
    _run_ffmpeg(
        [
            "-i", str(video_no_audio),
            "-i", str(actual_audio),
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
            str(video_with_audio),
        ],
        description="오디오 합성",
    )
    logger.info("오디오 합성 완료: %s", video_with_audio.name)

    # 4.5. PIP 오버레이
    if character_mode == "pip" and avatar_overlays:
        # 시간 기반 아바타 오버레이 (step4b에서 생성된 장면별 아바타)
        intro_dur = INTRO_DURATION_SECONDS if intro_title else 0.0
        scene_timing_map = _calculate_scene_timing_map(
            clip_durations, clip_scene_ids, transition, transition_duration, intro_dur,
        )
        video_with_pip = temp_dir / "video_with_pip.mp4"
        _overlay_avatars_timed(
            video_with_audio,
            avatar_overlays,
            scene_timing_map,
            video_with_pip,
            video_width,
            video_height,
        )
        video_with_audio = video_with_pip
    elif character_mode == "pip" and character_image_path and Path(character_image_path).exists():
        # 폴백: 정적 PIP 오버레이 (avatar_overlays 없을 때)
        video_with_pip = temp_dir / "video_with_pip.mp4"
        _overlay_pip(
            video_with_audio,
            character_image_path,
            video_with_pip,
            video_width,
            video_height,
            pip_position,
        )
        video_with_audio = video_with_pip

    # 5. 자막 하드코딩
    ss = {**SUBTITLE_DEFAULTS, **(subtitle_style or {})}
    ass_color = _hex_to_ass_color(ss["color"])
    ass_bg = _hex_to_ass_color(ss["bg_color"])
    alignment = SUBTITLE_POSITION_MAP.get(ss["position"], 2)
    force_style = (
        f"FontName={ss['font']},FontSize={ss['size']},"
        f"PrimaryColour={ass_color},BackColour={ass_bg},"
        f"Alignment={alignment},BorderStyle=4,MarginV=30"
    )

    output_file = final_dir / "video_output.mp4"

    # FFmpeg subtitles 필터: 경로 내 특수문자 이스케이프 (한글, 콜론, 백슬래시, 따옴표)
    escaped_sub = str(subtitle_file).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")

    _run_ffmpeg(
        [
            "-i", str(video_with_audio),
            "-vf", f"subtitles='{escaped_sub}':force_style='{force_style}'",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", str(VIDEO_CRF),
            "-c:a", "copy",
            str(output_file),
        ],
        description="자막 하드코딩",
    )
    logger.info("자막 하드코딩 완료: %s (폰트: %s, 크기: %s, 위치: %s)", output_file.name, ss["font"], ss["size"], ss["position"])

    render_time = time.time() - start_time
    file_size_mb = output_file.stat().st_size / (1024 * 1024)
    total_duration_sec = tts_result["total_duration_ms"] / 1000.0
    if transition is not None and len(clip_durations) > 1:
        overlap = (len(clip_durations) - 1) * transition_duration
        total_duration_sec -= overlap
    if intro_title:
        total_duration_sec += INTRO_DURATION_SECONDS
    if outro_text:
        total_duration_sec += OUTRO_DURATION_SECONDS

    logger.info(
        "렌더링 완료 — 파일: %s, 크기: %.1f MB, 렌더링 시간: %.1f초",
        output_file.name, file_size_mb, render_time,
    )

    return {
        "step": 7,
        "output_file": str(output_file),
        "resolution": f"{video_width}x{video_height}",
        "duration_seconds": round(total_duration_sec, 1),
        "file_size_mb": round(file_size_mb, 1),
        "video_codec": "H.264",
        "audio_codec": "AAC",
        "framerate": VIDEO_FPS,
        "subtitle_mode": "hardcoded",
        "transition": transition or "none",
        "transition_duration": transition_duration if transition else 0,
        "bgm": bgm_path or "none",
        "intro": intro_title or "none",
        "outro": outro_text or "none",
        "ken_burns": ken_burns_mode if ken_burns else "off",
        "subtitle_style": ss,
        "character_mode": character_mode,
        "pip_position": pip_position if character_mode == "pip" else "none",
        "render_time_seconds": round(render_time, 1),
    }
