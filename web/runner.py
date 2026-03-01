"""파이프라인 실행기 + QueueLogHandler

파이프라인 step 함수들을 직접 호출하고,
로그 메시지를 Queue에 전달하여 SSE 스트리밍을 지원한다.
"""

from __future__ import annotations

import logging
import time
import traceback
from pathlib import Path
from queue import Queue
from threading import Thread
from typing import Any

from pipeline.config import (
    ASPECT_RATIO_MAP,
    AUDIO_DIR,
    BGM_DIR,
    BGM_VOLUME_DEFAULT,
    FINAL_DIR,
    IMAGES_DIR,
    INPUT_DIR,
    SUBTITLES_DIR,
    TEMP_DIR,
    TRANSITION_MAP,
    VIDEOS_DIR,
    get_gemini_client,
)
from pipeline.step0_script_gen import generate_script
from pipeline.step1_script import load_and_clean
from pipeline.step2_split import split_script
from pipeline.step3_image_prompt import generate_image_prompts
from pipeline.step4_image_gen import generate_images
from pipeline.step4_video_fetch import fetch_pexels_videos
from pipeline.step4b_avatar import generate_avatar_composites
from pipeline.step5_tts import generate_tts
from pipeline.step6_subtitle import generate_subtitles
from pipeline.step7_render import render_video
from pipeline.step8_thumbnail import generate_thumbnail


class QueueLogHandler(logging.Handler):
    """로그 메시지를 Queue에 전달하는 핸들러."""

    def __init__(self, queue: Queue):
        super().__init__()
        self.queue = queue

    def emit(self, record: logging.LogRecord):
        try:
            msg = self.format(record)
            self.queue.put({
                "type": "log",
                "level": record.levelname,
                "message": msg,
                "timestamp": time.time(),
            })
        except Exception:
            self.handleError(record)


# 인메모리 job 저장소
_jobs: dict[str, dict[str, Any]] = {}
_running_job_id: str | None = None

# Step별 예상 소요 시간 (초) — scene_count 기반으로 보정됨
STEP_ESTIMATES = {
    1: 2,     # 대본 정규화
    2: 30,    # 대본 분할 (Gemini)
    3: 30,    # 이미지 프롬프트 생성
    4: 120,   # 이미지 생성 — 장면 수에 비례 (기본 10장면 기준)
    5: 60,    # TTS 음성 생성 — 장면 수에 비례
    6: 3,     # 자막 생성
    7: 60,    # MP4 렌더링
    8: 10,    # 썸네일 생성
}


def get_job(job_id: str) -> dict | None:
    return _jobs.get(job_id)


def is_running() -> bool:
    return _running_job_id is not None


def prepare_script(params: dict) -> dict:
    """대본을 준비하고 텍스트를 반환한다 (Step 0 또는 파일 읽기).

    Returns:
        {"script_text": str, "char_count": int, "source": "ai"|"file"}
    """
    source_type = params.get("source_type", "ai")

    if source_type == "file":
        script_path = params.get("script_path")
        if not script_path:
            raise ValueError("대본 파일 경로가 필요합니다.")
        text = Path(script_path).read_text(encoding="utf-8")
        return {"script_text": text, "char_count": len(text), "source": "file"}
    else:
        topic = params.get("topic", "")
        if not topic:
            raise ValueError("대본 생성 주제를 입력해주세요.")
        client = get_gemini_client()
        step0 = generate_script(
            topic=topic,
            client=client,
            length=params.get("script_length", "medium"),
            tone=params.get("script_tone", "storytelling"),
        )
        return {
            "script_text": step0["script_text"],
            "char_count": step0["char_count"],
            "source": "ai",
            "script_path": step0["script_path"],
        }


def _resolve_bgm_path(bgm: str, mood: str) -> str | None:
    if bgm == "auto":
        bgm_file = BGM_DIR / f"{mood}.mp3"
        if bgm_file.exists():
            return str(bgm_file)
        if BGM_DIR.exists():
            for f in BGM_DIR.glob("*.mp3"):
                return str(f)
        return None
    else:
        if Path(bgm).exists():
            return bgm
        return None


def _emit(queue: Queue, event_type: str, data: dict):
    queue.put({"type": event_type, **data})


def _calc_remaining(step_times: dict, current_step: int, scene_count: int, has_thumbnail: bool) -> float:
    """남은 예상 시간(초)을 계산한다."""
    remaining = 0.0
    for step_id, base_time in STEP_ESTIMATES.items():
        if step_id <= current_step:
            continue
        if step_id == 8 and not has_thumbnail:
            continue
        # 장면 수에 비례하는 step 보정
        if step_id in (4, 5) and scene_count > 0:
            adjusted = base_time * (scene_count / 10.0)
        else:
            adjusted = base_time
        remaining += adjusted
    return round(remaining, 0)


def start_pipeline(job_id: str, params: dict) -> Queue:
    """파이프라인을 백그라운드 스레드에서 실행하고, 진행 이벤트를 전달할 Queue를 반환한다."""
    global _running_job_id

    queue: Queue = Queue()
    job = {
        "id": job_id,
        "status": "running",
        "params": params,
        "queue": queue,
        "results": {},
        "error": None,
        "output_file": None,
        "thumbnail_file": None,
    }
    _jobs[job_id] = job
    _running_job_id = job_id

    thread = Thread(target=_run, args=(job,), daemon=True)
    thread.start()
    return queue


def _run(job: dict):
    """실제 파이프라인 실행 (스레드 내부). Step 0은 이미 완료됨 (대본 리뷰 후 시작)."""
    global _running_job_id

    queue: Queue = job["queue"]
    params = job["params"]
    results = {}

    # 로그 핸들러 설정 — 루트 "pipeline" 로거에만 추가 (propagation으로 하위 모듈 캡처)
    handler = QueueLogHandler(queue)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%H:%M:%S"))
    pipeline_logger = logging.getLogger("pipeline")
    pipeline_logger.addHandler(handler)

    step_times: dict[int, float] = {}
    scene_count = 0
    thumbnail = params.get("thumbnail", False)

    try:
        pipeline_start = time.time()

        # 이전 실행 결과 정리 — 디렉토리별 기존 파일 삭제
        for cleanup_dir in [IMAGES_DIR, VIDEOS_DIR, AUDIO_DIR, SUBTITLES_DIR, TEMP_DIR]:
            for old_file in cleanup_dir.glob("*"):
                if old_file.is_file():
                    old_file.unlink()
        pipeline_logger.info("이전 실행 파일 정리 완료")

        aspect_ratio = params.get("aspect_ratio", "16:9")
        video_width, video_height = ASPECT_RATIO_MAP.get(aspect_ratio, (1920, 1080))
        mood = params.get("mood", "cinematic")
        style = params.get("style", "photorealistic")
        speed = params.get("speed", 0.0)
        target_duration = params.get("duration", 0)
        transition = params.get("transition", "none")
        transition_duration = params.get("transition_duration", 0.5)
        bgm = params.get("bgm")
        bgm_volume = params.get("bgm_volume", BGM_VOLUME_DEFAULT)
        multi_voice = params.get("multi_voice", False)
        voice_name = params.get("voice_name")
        intro_title = params.get("intro_title") or None
        outro_text = params.get("outro_text") or None
        ken_burns = params.get("ken_burns", False)
        ken_burns_mode = params.get("ken_burns_mode", "random")
        character = params.get("character")
        character_mode = params.get("character_mode", "integrated")
        pip_position = params.get("pip_position", "bottom-right")
        bg_source = params.get("bg_source", "ai_image")

        # PIP 모드: step3/4에 캐릭터를 전달하지 않음 (순수 배경 이미지 생성)
        character_for_prompt = character if character_mode == "integrated" else None

        subtitle_style = {
            "font": params.get("sub_font", "AppleSDGothicNeo"),
            "size": int(params.get("sub_size", 24)),
            "color": params.get("sub_color", "#FFFFFF"),
            "position": params.get("sub_position", "bottom"),
            "bg_color": params.get("sub_bg", "#00000080"),
        }

        # 대본 텍스트는 이미 리뷰를 거쳐 전달됨
        script_path = params.get("script_path")
        if not script_path:
            raise ValueError("대본 파일 경로가 필요합니다.")

        # Gemini 클라이언트
        client = get_gemini_client()

        # 초기 예상 시간 전송
        total_est = _calc_remaining(step_times, 0, 10, thumbnail)
        _emit(queue, "estimate", {"remaining_seconds": total_est})

        # Step 1
        step_start = time.time()
        _emit(queue, "step_start", {"step": 1, "name": "대본 입력 & 정규화"})
        step1 = load_and_clean(script_path)
        results["step1"] = step1
        step_times[1] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 1})
        _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 1, 10, thumbnail)})

        # Step 2
        step_start = time.time()
        _emit(queue, "step_start", {"step": 2, "name": "대본 분할"})
        step2 = split_script(step1["cleaned_script"], client, target_duration=target_duration)
        results["step2"] = step2
        scene_count = step2["total_scenes"]
        step_times[2] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 2, "scene_count": scene_count})
        _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 2, scene_count, thumbnail)})

        # Step 3
        step_start = time.time()
        _emit(queue, "step_start", {"step": 3, "name": "이미지 프롬프트 생성"})
        step3 = generate_image_prompts(
            step2["scenes"], client,
            mood=mood, style=style,
            aspect_ratio=aspect_ratio,
            character_path=character_for_prompt,
        )
        results["step3"] = step3
        step_times[3] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 3})
        _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 3, scene_count, thumbnail)})

        # Step 4
        step_start = time.time()
        if bg_source == "pexels_video":
            _emit(queue, "step_start", {"step": 4, "name": f"Pexels 영상 검색 ({scene_count}장)"})
            pexels_orientation = "portrait" if aspect_ratio == "9:16" else "landscape"
            step4 = fetch_pexels_videos(
                step3["image_prompts"], VIDEOS_DIR,
                orientation=pexels_orientation,
                scenes=step2["scenes"],
                client=client,
            )
        else:
            _emit(queue, "step_start", {"step": 4, "name": f"이미지 생성 ({scene_count}장)"})
            step4 = generate_images(
                step3["image_prompts"], client, IMAGES_DIR,
                character_image_path=character_for_prompt,
            )
        results["step4"] = step4
        step_times[4] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 4})
        _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 4, scene_count, thumbnail)})

        # Step 4b: 장면별 아바타 생성 (PIP 모드 + 캐릭터 있을 때)
        avatar_overlays = None
        if character_mode == "pip" and character:
            step_start = time.time()
            _emit(queue, "step_start", {"step": "4b", "name": f"아바타 생성 ({scene_count}장)"})
            step4b = generate_avatar_composites(
                images_result=step4,
                scenes=step2["scenes"],
                image_prompts=step3["image_prompts"],
                client=client,
                output_dir=IMAGES_DIR,
                character_image_path=character,
                video_width=video_width,
                video_height=video_height,
                pip_position=pip_position,
            )
            results["step4b"] = step4b
            avatar_overlays = step4b.get("avatar_overlays")
            _emit(queue, "step_complete", {"step": "4b", "composited": step4b["composited_count"]})
            pipeline_logger.info(
                "Step 4b 완료 — %d/%d 장면 아바타 생성",
                step4b["composited_count"], step4b["total_scenes"],
            )

        # Step 5
        step_start = time.time()
        _emit(queue, "step_start", {"step": 5, "name": "TTS 음성 생성"})
        # 발화 속도: 사용자가 명시적으로 설정한 경우에만 적용.
        # target_duration은 대본 생성(step0)과 장면 분할(step2)에서 이미 반영되므로
        # TTS 속도를 강제로 조절하지 않음 (음성 늘어짐 방지).
        speaking_rate = speed if speed > 0 else 0.0

        step5 = generate_tts(
            step2["scenes"], AUDIO_DIR,
            speaking_rate=speaking_rate,
            multi_voice=multi_voice,
            gemini_client=client if multi_voice else None,
            voice_name=voice_name,
        )
        results["step5"] = step5
        step_times[5] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 5})
        _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 5, scene_count, thumbnail)})

        # Step 6
        step_start = time.time()
        _emit(queue, "step_start", {"step": 6, "name": "자막 생성"})
        step6 = generate_subtitles(step5, SUBTITLES_DIR)
        results["step6"] = step6
        step_times[6] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 6})
        _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 6, scene_count, thumbnail)})

        # BGM
        resolved_bgm = None
        if bgm:
            resolved_bgm = _resolve_bgm_path(bgm, mood)

        # Step 7
        step_start = time.time()
        _emit(queue, "step_start", {"step": 7, "name": "MP4 렌더링"})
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
            character_image_path=character if character_mode == "pip" else None,
            character_mode=character_mode,
            pip_position=pip_position,
            avatar_overlays=avatar_overlays,
        )
        results["step7"] = step7
        step_times[7] = time.time() - step_start
        _emit(queue, "step_complete", {"step": 7})

        # Step 8: 썸네일 (옵션)
        if thumbnail:
            _emit(queue, "estimate", {"remaining_seconds": _calc_remaining(step_times, 7, scene_count, thumbnail)})
            step_start = time.time()
            _emit(queue, "step_start", {"step": 8, "name": "썸네일 생성"})
            thumb_title = intro_title or step1["cleaned_script"].split("\n")[0][:50]
            step8 = generate_thumbnail(
                step4, thumb_title, FINAL_DIR,
                video_width=video_width,
                video_height=video_height,
            )
            results["step8"] = step8
            job["thumbnail_file"] = step8.get("thumbnail_path")
            step_times[8] = time.time() - step_start
            _emit(queue, "step_complete", {"step": 8})

        total_time = time.time() - pipeline_start
        job["output_file"] = step7.get("output_file")
        job["results"] = results
        job["status"] = "completed"

        _emit(queue, "estimate", {"remaining_seconds": 0})
        _emit(queue, "pipeline_complete", {
            "total_time": round(total_time, 1),
            "output_file": step7.get("output_file"),
            "thumbnail_file": job.get("thumbnail_file"),
            "duration_seconds": step7.get("duration_seconds"),
            "file_size_mb": step7.get("file_size_mb"),
        })

    except Exception as e:
        job["status"] = "error"
        job["error"] = str(e)
        _emit(queue, "pipeline_error", {
            "error": str(e),
            "traceback": traceback.format_exc(),
        })
    finally:
        _running_job_id = None
        pipeline_logger.removeHandler(handler)
