from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from google.cloud import texttospeech
from mutagen.mp3 import MP3
from pydub import AudioSegment

from pipeline.config import (
    PRONUNCIATION_DICT,
    TTS_LANGUAGE_CODE,
    TTS_PITCH,
    TTS_SAMPLE_RATE,
    TTS_SPEAKING_RATE,
    TTS_VOICE_NAME,
    VOICE_MAP,
    SILENCE_BETWEEN_SCENES_MS,
)

logger = logging.getLogger(__name__)


def _get_mp3_duration_ms(file_path: Path) -> int:
    """mutagen으로 MP3 파일의 duration을 밀리초로 반환한다."""
    audio = MP3(str(file_path))
    return int(audio.info.length * 1000)


def _text_to_ssml(text: str, speaking_rate: float = 1.0) -> str:
    """일반 텍스트를 SSML로 변환한다. 발음 사전 적용 + 구두점 뒤에 자연스러운 휴지(pause)를 삽입.

    Args:
        speaking_rate: 발화 속도. 1.0보다 크면 break 시간을 비례 축소한다.
    """
    # XML 특수문자 이스케이프
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    # 발음 사전 적용: 외래어를 SSML <sub> 태그로 변환
    for word, alias in PRONUNCIATION_DICT.items():
        if word in text:
            text = text.replace(word, f'<sub alias="{alias}">{word}</sub>')

    # 속도에 비례하여 휴지 시간 스케일링 (최소 100ms)
    sentence_break = max(100, int(400 / speaking_rate))
    comma_break = max(50, int(200 / speaking_rate))

    # 마침표/물음표/느낌표 뒤 → 스케일된 휴지
    text = re.sub(r'([.!?])(\s*)', rf'\1<break time="{sentence_break}ms"/>\2', text)
    # 쉼표 뒤 → 스케일된 휴지
    text = re.sub(r'(,)(\s*)', rf'\1<break time="{comma_break}ms"/>\2', text)

    return f"<speak>{text}</speak>"


def _analyze_voice_roles(scenes: list[dict], gemini_client) -> list[str]:
    """Gemini로 각 장면의 화자 역할을 분석한다.

    Returns:
        각 장면에 대한 역할 리스트 ("narrator", "male", "female")
    """
    from pipeline.config import GEMINI_FLASH_MODEL

    scenes_text = []
    for s in scenes:
        scenes_text.append(f"장면 {s['scene_id']}: {s['text']}")

    prompt = f"""\
다음 영상 대본의 각 장면을 분석하여, 각 장면에 가장 적합한 화자 역할을 판단하세요.

## 역할 종류
- narrator: 내레이션, 설명, 해설 (기본)
- male: 남성 캐릭터의 대사, 남성 화자가 적합한 경우
- female: 여성 캐릭터의 대사, 여성 화자가 적합한 경우

## 판단 기준
- 대사 형태("~라고 말했다", 따옴표 등)가 있으면 캐릭터 대사로 판단
- 설명이나 해설이면 narrator
- 화자를 특정할 수 없으면 narrator

## 장면 데이터
{chr(10).join(scenes_text)}

## 출력 형식
반드시 JSON만 출력하세요. 다른 텍스트는 포함하지 마세요.
{{"roles": ["narrator", "male", "female", ...]}}

roles 배열의 길이는 반드시 {len(scenes)}개여야 합니다.
"""

    response = gemini_client.models.generate_content(
        model=GEMINI_FLASH_MODEL,
        contents=prompt,
    )

    # JSON 파싱
    text = response.text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        parsed = json.loads(match.group(1))
    elif text.startswith("{"):
        parsed = json.loads(text)
    else:
        logger.warning("Gemini 음성 역할 분석 실패, 기본값(narrator) 사용")
        return ["narrator"] * len(scenes)

    roles = parsed.get("roles", [])

    # 길이 검증 및 유효값 필터
    valid_roles = set(VOICE_MAP.keys())
    result = []
    for i, scene in enumerate(scenes):
        role = roles[i] if i < len(roles) else "narrator"
        if role not in valid_roles:
            role = "narrator"
        result.append(role)

    logger.info("음성 역할 분석 완료: %s", result)
    return result


def generate_tts(
    scenes: list[dict],
    output_dir: Path,
    speaking_rate: float = 0,
    multi_voice: bool = False,
    gemini_client=None,
    voice_name: str | None = None,
) -> dict:
    """각 장면의 텍스트를 Google Cloud TTS로 음성 변환한다.

    Args:
        speaking_rate: 발화 속도 (0.25~4.0). 0이면 config 기본값 사용.
        multi_voice: True이면 장면별 다른 음성 사용.
        gemini_client: multi_voice 사용 시 필요한 Gemini 클라이언트.
        voice_name: 기본 음성 모드에서 사용할 음성 이름 (None이면 config 기본값).
    """
    rate = speaking_rate if speaking_rate > 0 else TTS_SPEAKING_RATE
    default_voice = voice_name or TTS_VOICE_NAME

    # 멀티 음성: 역할 분석
    voice_roles = None
    if multi_voice and gemini_client:
        logger.info("멀티 음성 모드: Gemini로 화자 역할 분석 중...")
        voice_roles = _analyze_voice_roles(scenes, gemini_client)
    else:
        if multi_voice and not gemini_client:
            logger.warning("멀티 음성 모드이지만 Gemini 클라이언트가 없어 기본 음성을 사용합니다.")

    logger.info("TTS 생성 시작 (%d개 장면, 발화 속도: %.2f, 음성: %s, 멀티 음성: %s)", len(scenes), rate, default_voice, multi_voice)

    client = texttospeech.TextToSpeechClient()

    audio_segments = []
    scene_audio_files = []

    for i, scene in enumerate(scenes):
        scene_id = scene["scene_id"]
        text = scene["text"]
        file_name = f"scene_{scene_id:03d}.mp3"
        file_path = output_dir / file_name

        # 멀티 음성: 장면별 음성 선택
        if voice_roles:
            role = voice_roles[i]
            scene_voice = VOICE_MAP.get(role, default_voice)
            logger.info("장면 %d: 역할=%s, 음성=%s", scene_id, role, scene_voice)
        else:
            scene_voice = default_voice

        # Neural2 음성은 NEUTRAL 젠더 미지원 — 음성 이름으로 젠더 자동 결정
        if "Neural2-A" in scene_voice:
            ssml_gender = texttospeech.SsmlVoiceGender.FEMALE
        elif "Neural2-C" in scene_voice:
            ssml_gender = texttospeech.SsmlVoiceGender.MALE
        else:
            ssml_gender = texttospeech.SsmlVoiceGender.NEUTRAL

        voice = texttospeech.VoiceSelectionParams(
            language_code=TTS_LANGUAGE_CODE,
            name=scene_voice,
            ssml_gender=ssml_gender,
        )

        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.MP3,
            sample_rate_hertz=TTS_SAMPLE_RATE,
            speaking_rate=rate,
            pitch=TTS_PITCH,
            effects_profile_id=["headphone-class-device"],
        )

        ssml_text = _text_to_ssml(text, speaking_rate=rate)
        synthesis_input = texttospeech.SynthesisInput(ssml=ssml_text)

        response = client.synthesize_speech(
            input=synthesis_input,
            voice=voice,
            audio_config=audio_config,
        )

        file_path.write_bytes(response.audio_content)
        duration_ms = _get_mp3_duration_ms(file_path)

        logger.info("장면 %d TTS 완료: %s (%d ms)", scene_id, file_name, duration_ms)

        # 장면 사이 쉼도 속도에 비례 스케일링 (최소 100ms)
        scaled_silence = max(100, int(SILENCE_BETWEEN_SCENES_MS / rate))

        audio_segments.append({
            "scene_id": scene_id,
            "file_path": str(file_path),
            "duration_ms": duration_ms,
            "silence_after_ms": scaled_silence,
            "text": text,
            "voice_name": scene_voice,
        })
        scene_audio_files.append(file_path)

    # 전체 오디오 연결 (pydub) — 장면별 스케일된 쉼 사용
    logger.info("전체 내레이션 파일 생성 중...")
    combined = AudioSegment.empty()

    for i, audio_file in enumerate(scene_audio_files):
        segment = AudioSegment.from_mp3(str(audio_file))
        combined += segment
        if i < len(scene_audio_files) - 1:
            seg_silence = audio_segments[i]["silence_after_ms"]
            combined += AudioSegment.silent(duration=seg_silence)

    full_path = output_dir / "full_narration.mp3"
    combined.export(str(full_path), format="mp3")
    total_duration_ms = len(combined)

    logger.info("전체 내레이션 저장: %s (%d ms)", full_path.name, total_duration_ms)

    return {
        "step": 5,
        "service": "Google Cloud Text-to-Speech",
        "voice_name": default_voice,
        "multi_voice": multi_voice,
        "language_code": TTS_LANGUAGE_CODE,
        "audio_config": {
            "encoding": "MP3",
            "sample_rate_hertz": TTS_SAMPLE_RATE,
            "speaking_rate": rate,
            "pitch": TTS_PITCH,
        },
        "audio_segments": audio_segments,
        "total_audio_path": str(full_path),
        "total_duration_ms": total_duration_ms,
    }
