"""settings.json 기반 API 키 관리.

settings.json 우선, .env 폴백.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# 패키지 모드에서는 쓰기 가능 경로 사용
_data_dir = os.environ.get("VIDEO_APP_DATA_DIR")
if _data_dir:
    SETTINGS_PATH = Path(_data_dir) / "settings.json"
else:
    SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.json"

# 관리 대상 키 목록
REQUIRED_KEYS = ["GEMINI_API_KEY", "PEXELS_API_KEY"]
OPTIONAL_KEYS = ["GOOGLE_APPLICATION_CREDENTIALS"]


def _ensure_file() -> None:
    """settings.json이 없으면 빈 파일 생성."""
    if not SETTINGS_PATH.exists():
        SETTINGS_PATH.write_text("{}", encoding="utf-8")


def load_settings() -> dict:
    """settings.json을 dict로 반환."""
    _ensure_file()
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_settings(data: dict) -> None:
    """data를 settings.json에 저장."""
    current = load_settings()
    current.update(data)
    SETTINGS_PATH.write_text(
        json.dumps(current, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_api_key(name: str) -> str:
    """settings.json 우선, .env 폴백으로 키 반환."""
    settings = load_settings()
    value = settings.get(name, "").strip()
    if value:
        return value
    return os.getenv(name, "")


def mask_key(value: str) -> str:
    """키 값을 마스킹. 마지막 4자만 표시."""
    if not value or len(value) <= 4:
        return value
    return "*" * (len(value) - 4) + value[-4:]


def get_settings_status() -> dict:
    """필수 키 설정 여부 확인."""
    status = {}
    all_set = True
    for key in REQUIRED_KEYS:
        val = get_api_key(key)
        is_set = bool(val)
        status[key] = is_set
        if not is_set:
            all_set = False
    for key in OPTIONAL_KEYS:
        val = get_api_key(key)
        status[key] = bool(val)
    status["all_required_set"] = all_set
    return status
