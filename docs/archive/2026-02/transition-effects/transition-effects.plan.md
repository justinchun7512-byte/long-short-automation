# 영상 전환 효과 (Transition Effects)

> **Feature**: transition-effects
> **Status**: Plan
> **Created**: 2026-02-27
> **Level**: Dynamic

---

## 1. 목적

현재 파이프라인은 장면 간 단순 컷(cut) 전환만 지원한다. 장면 사이에 페이드, 슬라이드, 디졸브 등 전환 효과를 적용하여 영상 품질을 높인다.

## 2. CLI 인터페이스

```bash
python main.py input/script.txt --transition fade      # 모든 장면에 fade 적용
python main.py input/script.txt --transition slide --transition-duration 0.8
python main.py input/script.txt --transition none       # 전환 효과 없음 (기본)
```

| 옵션 | 값 | 기본값 |
|------|-----|--------|
| `--transition` | `none`, `fade`, `dissolve`, `slide-left`, `slide-right`, `wipe-left`, `wipe-right` | `none` |
| `--transition-duration` | `0.3` ~ `2.0` (초) | `0.5` |

## 3. 지원 전환 효과

FFmpeg `xfade` 필터 기반:

| 이름 | FFmpeg xfade 값 | 설명 |
|------|-----------------|------|
| `fade` | `fade` | 검은 화면으로 페이드 아웃/인 |
| `dissolve` | `dissolve` | 두 장면이 겹치며 전환 |
| `slide-left` | `slideleft` | 다음 장면이 왼쪽에서 밀고 들어옴 |
| `slide-right` | `slideright` | 다음 장면이 오른쪽에서 밀고 들어옴 |
| `wipe-left` | `wipeleft` | 왼쪽으로 닦아내듯 전환 |
| `wipe-right` | `wiperight` | 오른쪽으로 닦아내듯 전환 |

## 4. 핵심 기술 사항

### 4.1 현재 렌더링 흐름 (step7_render.py)
```
이미지 → 개별 클립 생성 → concat demuxer로 연결 → 오디오 합성 → 자막
```

### 4.2 변경 후 렌더링 흐름
```
이미지 → 개별 클립 생성 → xfade 필터 체이닝으로 연결 → 오디오 합성 → 자막
```

### 4.3 xfade 필터 사용법
```
ffmpeg -i clip1.mp4 -i clip2.mp4 -i clip3.mp4 \
  -filter_complex "
    [0][1]xfade=transition=fade:duration=0.5:offset=T1[v01];
    [v01][2]xfade=transition=fade:duration=0.5:offset=T2[vout]
  " -map "[vout]" output.mp4
```
- `offset` = 이전 클립의 끝 시간 - transition_duration
- 전환 시간만큼 전체 영상 길이가 줄어듦 (N-1개 전환 × duration)

### 4.4 클립 길이 보정
- 전환 효과 사용 시 각 클립에 `transition_duration`만큼의 여유 시간이 필요
- 첫 번째 클립: 뒤에 transition_duration 추가
- 중간 클립: 앞뒤 각각 transition_duration/2 추가 (또는 뒤에만 추가)
- 마지막 클립: 추가 불필요

## 5. 수정 대상 파일

| 파일 | 변경 내용 |
|------|-----------|
| `pipeline/config.py` | `TRANSITION_MAP` 매핑 추가, 기본 전환 설정 상수 |
| `pipeline/step7_render.py` | `xfade` 필터 체이닝 렌더링 로직 추가 |
| `main.py` | `--transition`, `--transition-duration` CLI 옵션 추가 |

## 6. Scope

### In Scope
- 6가지 전환 효과 + none(기본)
- 전환 시간(duration) 조절
- 모든 장면 간에 동일한 전환 효과 적용
- 기존 `--transition none` 시 현재와 동일하게 동작 (하위 호환)

### Out of Scope
- 장면별 개별 전환 효과 지정
- 커스텀 전환 효과 (FFmpeg 필터 직접 입력)
- 오디오 크로스페이드

## 7. 검증 방법

```bash
# 기본 (전환 없음, 기존과 동일)
python main.py input/script.txt

# fade 전환
python main.py input/script.txt --transition fade

# dissolve + 긴 전환 시간
python main.py input/script.txt --transition dissolve --transition-duration 1.0

# 슬라이드 전환 + 세로 영상
python main.py input/script.txt --transition slide-left --aspect-ratio 9:16
```
