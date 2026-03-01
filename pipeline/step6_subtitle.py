import logging
import re
from pathlib import Path

from pipeline.config import SILENCE_BETWEEN_SCENES_MS

logger = logging.getLogger(__name__)

MAX_CHARS_PER_LINE_KO = 30
MIN_GAP_MS = 100


def _format_srt_time(ms: int) -> str:
    """밀리초를 SRT 타임스탬프 형식으로 변환한다."""
    hours = ms // 3_600_000
    minutes = (ms % 3_600_000) // 60_000
    seconds = (ms % 60_000) // 1_000
    millis = ms % 1_000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _split_into_chunks(text: str, max_chars: int = MAX_CHARS_PER_LINE_KO) -> list[str]:
    """긴 텍스트를 한 줄짜리 자막 청크 리스트로 분할한다.

    1차: 문장 부호(. ! ?)로 분할
    2차: 문장이 여전히 길면 쉼표(,)로 분할
    3차: 그래도 길면 max_chars 단위로 강제 분할
    """
    text = text.strip()
    if not text:
        return []

    # 1차: 문장 단위 분할 (마침표/물음표/느낌표 뒤에서 자르되, 구분자 포함)
    sentences = re.split(r'(?<=[.!?])\s*', text)
    sentences = [s.strip() for s in sentences if s.strip()]

    chunks = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            chunks.append(sentence)
            continue

        # 2차: 쉼표로 분할
        parts = re.split(r'(?<=,)\s*', sentence)
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if len(part) <= max_chars:
                chunks.append(part)
                continue

            # 3차: 강제 분할 — 공백 우선, 없으면 max_chars 단위
            while len(part) > max_chars:
                # max_chars 근처 공백 찾기
                break_pos = -1
                for j in range(min(max_chars, len(part) - 1), max(0, max_chars // 2), -1):
                    if part[j] == " ":
                        break_pos = j
                        break
                if break_pos == -1:
                    break_pos = max_chars

                chunks.append(part[:break_pos].strip())
                part = part[break_pos:].strip()
            if part:
                chunks.append(part)

    return chunks if chunks else [text]


def generate_subtitles(tts_result: dict, output_dir: Path) -> dict:
    """TTS 결과를 기반으로 SRT 자막 파일을 생성한다.

    장면 텍스트를 한 줄 단위로 분할하여 시간 배분한다.
    """
    logger.info("자막 생성 시작")

    audio_segments = tts_result["audio_segments"]
    entries = []
    srt_lines = []
    srt_index = 0

    current_time_ms = 0

    for i, seg in enumerate(audio_segments):
        scene_id = seg["scene_id"]
        duration_ms = seg["duration_ms"]
        text = seg["text"]

        scene_start_ms = current_time_ms
        scene_end_ms = scene_start_ms + duration_ms

        # 텍스트를 한 줄 청크로 분할
        chunks = _split_into_chunks(text)

        if not chunks:
            current_time_ms = scene_end_ms + seg.get("silence_after_ms", SILENCE_BETWEEN_SCENES_MS)
            continue

        # 청크별 시간 배분 (글자 수 비례)
        total_chars = sum(len(c) for c in chunks)
        chunk_start = scene_start_ms

        for j, chunk in enumerate(chunks):
            char_ratio = len(chunk) / total_chars if total_chars > 0 else 1.0 / len(chunks)
            chunk_duration = int(duration_ms * char_ratio)

            # 마지막 청크는 장면 끝까지
            if j == len(chunks) - 1:
                chunk_end = scene_end_ms
            else:
                chunk_end = chunk_start + chunk_duration

            srt_index += 1
            start_str = _format_srt_time(chunk_start)
            end_str = _format_srt_time(chunk_end)

            srt_lines.append(f"{srt_index}")
            srt_lines.append(f"{start_str} --> {end_str}")
            srt_lines.append(chunk)
            srt_lines.append("")

            entries.append({
                "scene_id": scene_id,
                "index": srt_index,
                "start_time": start_str,
                "end_time": end_str,
                "text": chunk,
            })

            chunk_start = chunk_end

        # 다음 장면 시작 시간
        silence_ms = seg.get("silence_after_ms", SILENCE_BETWEEN_SCENES_MS)
        current_time_ms = scene_end_ms + silence_ms
        if i < len(audio_segments) - 1:
            current_time_ms = max(current_time_ms, scene_end_ms + MIN_GAP_MS)

    # SRT 파일 저장
    srt_path = output_dir / "subtitles.srt"
    srt_content = "\n".join(srt_lines)
    srt_path.write_text(srt_content, encoding="utf-8")

    logger.info("SRT 자막 저장: %s (%d개 항목)", srt_path.name, len(entries))

    return {
        "step": 6,
        "subtitle_format": "srt",
        "subtitle_file": str(srt_path),
        "total_entries": len(entries),
        "entries": entries,
    }
