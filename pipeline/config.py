import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai

from web.settings_manager import get_api_key

load_dotenv()

# API Keys — settings.json 우선, .env 폴백
GEMINI_API_KEY = get_api_key("GEMINI_API_KEY")
PEXELS_API_KEY = get_api_key("PEXELS_API_KEY")

# Directories — 패키지 모드에서는 쓰기 가능 경로 사용
_data_dir = os.environ.get("VIDEO_APP_DATA_DIR")
if _data_dir:
    PROJECT_ROOT = Path(_data_dir)
else:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"
IMAGES_DIR = OUTPUT_DIR / "images"
VIDEOS_DIR = OUTPUT_DIR / "videos"
AUDIO_DIR = OUTPUT_DIR / "audio"
SUBTITLES_DIR = OUTPUT_DIR / "subtitles"
TEMP_DIR = OUTPUT_DIR / "temp"
FINAL_DIR = OUTPUT_DIR / "final"

# Ensure output directories exist
for d in [IMAGES_DIR, VIDEOS_DIR, AUDIO_DIR, SUBTITLES_DIR, TEMP_DIR, FINAL_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# Gemini models
GEMINI_FLASH_MODEL = "gemini-2.5-flash"
GEMINI_IMAGE_MODEL = "gemini-2.5-flash-image"

# TTS settings
TTS_VOICE_NAME = "ko-KR-Chirp3-HD-Charon"
TTS_LANGUAGE_CODE = "ko-KR"
TTS_SAMPLE_RATE = 24000
TTS_SPEAKING_RATE = 1.0
TTS_PITCH = 0.0
SILENCE_BETWEEN_SCENES_MS = 400

# Available voices for single-voice dropdown
AVAILABLE_VOICES = [
    {"id": "ko-KR-Chirp3-HD-Charon", "label": "Charon (내레이터)"},
    {"id": "ko-KR-Neural2-C", "label": "Neural2-C (남성)"},
    {"id": "ko-KR-Neural2-A", "label": "Neural2-A (여성)"},
]

# Multi-voice: role → Google Cloud TTS voice name
VOICE_MAP = {
    "narrator": "ko-KR-Chirp3-HD-Charon",
    "male":     "ko-KR-Neural2-C",
    "female":   "ko-KR-Neural2-A",
}

# BGM settings
BGM_DIR = INPUT_DIR / "bgm"
BGM_VOLUME_DEFAULT = 0.15
BGM_FADE_OUT_SECONDS = 3.0

# Intro/Outro settings
INTRO_DURATION_SECONDS = 3.0
OUTRO_DURATION_SECONDS = 3.0

# Aspect ratio → resolution mapping
ASPECT_RATIO_MAP = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1":  (1080, 1080),
    "4:3":  (1440, 1080),
}

# Transition effects: CLI name → FFmpeg xfade transition name
TRANSITION_MAP = {
    "none":        None,
    "fade":        "fade",
    "dissolve":    "dissolve",
    "slide-left":  "slideleft",
    "slide-right": "slideright",
    "wipe-left":   "wipeleft",
    "wipe-right":  "wiperight",
}

DEFAULT_TRANSITION = "none"
DEFAULT_TRANSITION_DURATION = 0.5

# Ken Burns effect
KEN_BURNS_ZOOM_RATIO = 1.15
KEN_BURNS_MODES = ["zoom-in", "zoom-out", "pan-left", "pan-right"]

# Subtitle styling
SUBTITLE_DEFAULTS = {
    "font": "AppleSDGothicNeo",
    "size": 24,
    "color": "#FFFFFF",
    "position": "bottom",
    "bg_color": "#00000080",
}
SUBTITLE_POSITION_MAP = {
    "bottom": 2,   # ASS Alignment: bottom-center
    "top": 8,      # top-center
    "center": 5,   # middle-center
}

# PIP overlay settings
PIP_SIZE_RATIO = 0.20       # 비디오 너비 대비 PIP 크기 비율
PIP_MARGIN = 30             # 화면 가장자리 여백 (px)
PIP_MARGIN_TOP = 60         # 상단 여백 (px) — Dynamic Island 안전 영역
PIP_POSITION_MAP = {
    "top-left":      "top-left",
    "top-center":    "top-center",
    "top-right":     "top-right",
    "bottom-left":   "bottom-left",
    "bottom-center": "bottom-center",
    "bottom-right":  "bottom-right",
}

# Avatar compositing settings (step4b)
AVATAR_WIDTH_RATIO = 0.20     # 비디오 너비 대비 캐릭터 바운딩 박스 너비 비율
AVATAR_HEIGHT_RATIO = 0.35    # 비디오 높이 대비 캐릭터 바운딩 박스 높이 비율
AVATAR_MARGIN_BOTTOM = 20     # 하단 여백 (px)

# Pronunciation dictionary: foreign words → Korean phonetic reading (for SSML <sub>)
PRONUNCIATION_DICT = {
    "스푸트니크": "스뿌뜨니크",
    "보이저": "보이저",
    "아폴로": "아폴로",
    "아르테미스": "아르테미스",
}

# AI script generation
SCRIPT_LENGTH_MAP = {"short": 300, "medium": 800, "long": 1500}

# Video settings (defaults for 16:9)
VIDEO_WIDTH = 1920
VIDEO_HEIGHT = 1080
VIDEO_FPS = 30
VIDEO_CRF = 18

# Korean speech rate: ~350 syllables per minute
KOREAN_SYLLABLES_PER_MINUTE = 350


def get_gemini_client() -> genai.Client:
    key = get_api_key("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY가 설정되지 않았습니다. 설정 페이지에서 입력하세요.")
    return genai.Client(api_key=key)
