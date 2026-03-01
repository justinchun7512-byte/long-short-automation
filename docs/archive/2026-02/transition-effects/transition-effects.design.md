# 영상 전환 효과 — Design Document

> **Feature**: transition-effects
> **Status**: Design
> **Created**: 2026-02-27
> **Plan Reference**: docs/01-plan/features/transition-effects.plan.md

---

## 1. Context

현재 step7_render.py는 장면별 클립을 생성한 뒤 FFmpeg concat demuxer로 단순 연결한다. 전환 효과를 적용하려면 concat 대신 `xfade` 필터를 체이닝하여 클립을 합성해야 한다.

**핵심 제약**: xfade는 두 입력 영상을 받아 전환하므로, N개 클립을 합성하려면 N-1회의 xfade를 체이닝해야 한다. 전환 구간만큼 전체 영상 길이가 줄어든다.

---

## 2. CLI 옵션 추가 (main.py)

```
python main.py input/script.txt \
  --transition fade \
  --transition-duration 0.5
```

| 옵션 | 타입 | 값 | 기본값 |
|------|------|-----|--------|
| `--transition` | choices | `none`, `fade`, `dissolve`, `slide-left`, `slide-right`, `wipe-left`, `wipe-right` | `none` |
| `--transition-duration` | float | `0.3` ~ `2.0` | `0.5` |

### 검증 규칙
- `--transition none`이면 `--transition-duration` 무시
- `--transition-duration`은 0.3~2.0 범위, 범위 외 시 parser.error()

---

## 3. 수정 파일 및 변경 내용

### 3.1 `pipeline/config.py` — TRANSITION_MAP 추가

```python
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
```

- CLI 옵션명 → FFmpeg xfade transition 이름 매핑
- `none`은 `None`으로 매핑 → 전환 효과 미적용 분기에 사용

### 3.2 `pipeline/step7_render.py` — xfade 필터 체이닝

#### 시그니처 변경

```python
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
) -> dict:
```

#### 렌더링 분기 로직

```
if transition is None:
    # 기존 로직: concat demuxer로 연결
else:
    # 새 로직: xfade 필터 체이닝으로 연결
```

#### xfade 체이닝 상세 로직

**함수 추가**: `_build_xfade_filter(clip_durations, transition, transition_duration)`

입력:
- `clip_durations`: 각 클립의 길이(초) 리스트
- `transition`: FFmpeg xfade transition 이름 (예: "fade")
- `transition_duration`: 전환 시간(초)

출력:
- `filter_complex` 문자열

로직:
```
offsets = []
cumulative = 0
for i, dur in enumerate(clip_durations[:-1]):
    cumulative += dur - transition_duration
    offsets.append(cumulative)

filters = []
for i in range(len(clip_durations) - 1):
    if i == 0:
        input_label = "[0][1]"
    else:
        input_label = f"[v{i-1}][{i+1}]"

    if i == len(clip_durations) - 2:
        output_label = "[vout]"
    else:
        output_label = f"[v{i}]"

    filters.append(
        f"{input_label}xfade=transition={transition}"
        f":duration={transition_duration}:offset={offsets[i]}{output_label}"
    )

return ";".join(filters)
```

#### xfade 합성 FFmpeg 호출

```python
inputs = []
for clip in clip_paths:
    inputs.extend(["-i", str(clip)])

filter_str = _build_xfade_filter(clip_durations, transition, transition_duration)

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
```

#### 마지막 클립 처리 변경

- **transition이 None일 때**: 기존과 동일 (마지막 클립 무음 없이 재생성)
- **transition이 있을 때**: 모든 클립을 동일하게 생성 (마지막 클립도 silence 포함), xfade가 전환 구간을 처리하므로 별도 재생성 불필요

#### 영상 길이 보정

전환 효과 사용 시 전체 영상 길이 변화:
```
총_줄어드는_시간 = (클립수 - 1) × transition_duration
```
- 이 값은 결과 dict의 `duration_seconds` 계산에 반영

### 3.3 `main.py` — CLI 옵션 2개 추가

#### argparse 추가

```python
parser.add_argument(
    "--transition",
    choices=["none", "fade", "dissolve", "slide-left", "slide-right", "wipe-left", "wipe-right"],
    default="none",
    help="장면 전환 효과 (기본: none)",
)
parser.add_argument(
    "--transition-duration",
    type=float,
    default=0.5,
    help="전환 효과 시간(초) 0.3~2.0 (기본: 0.5)",
)
```

#### 검증

```python
if args.transition_duration < 0.3 or args.transition_duration > 2.0:
    parser.error("--transition-duration은 0.3~2.0 범위여야 합니다.")
```

#### run_pipeline 시그니처 변경

```python
def run_pipeline(
    ...,
    transition: str = "none",
    transition_duration: float = 0.5,
) -> dict:
```

#### step7 호출 시 전달

```python
from pipeline.config import TRANSITION_MAP

xfade_transition = TRANSITION_MAP.get(transition)

step7 = render_video(
    step4, step5, step6, TEMP_DIR, FINAL_DIR,
    video_width=video_width,
    video_height=video_height,
    transition=xfade_transition,
    transition_duration=transition_duration,
)
```

- `TRANSITION_MAP`에서 CLI 값을 FFmpeg 값으로 변환
- `"none"` → `None` → step7에서 기존 concat 로직 사용

#### 로깅 추가

기존 옵션 로깅 라인에 transition 정보 추가:
```python
logger.info(
    "옵션: ..., transition=%s, transition_duration=%.1f",
    ..., transition, transition_duration,
)
```

---

## 4. 구현 순서

1. `pipeline/config.py` — TRANSITION_MAP, 기본값 상수 추가
2. `pipeline/step7_render.py` — `_build_xfade_filter()` 함수 추가 + render_video 분기 로직
3. `main.py` — CLI 옵션 2개 추가 + run_pipeline 연결

---

## 5. 하위 호환성

| 시나리오 | 동작 |
|----------|------|
| `--transition` 미지정 | 기본값 `none` → 기존 concat 로직 사용 |
| `--transition none` 명시 | 기존과 동일 |
| `--transition fade` | xfade 필터 사용 |
| `--transition-duration` 미지정 + `--transition fade` | 기본 0.5초 적용 |

기존 CLI 호출(`python main.py input/script.txt`)은 변경 없이 동일하게 동작한다.
