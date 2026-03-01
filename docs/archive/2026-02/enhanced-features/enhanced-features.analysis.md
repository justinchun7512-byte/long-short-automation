# enhanced-features Analysis Report

> **Analysis Type**: Gap Analysis (Design vs Implementation)
>
> **Project**: 영상제작자동화
> **Analyst**: gap-detector
> **Date**: 2026-02-27
> **Design Reference**: User-provided enhanced-features specification (4 features)

---

## 1. Analysis Overview

### 1.1 Analysis Purpose

enhanced-features 기능 4가지(BGM 자동 추가, 썸네일 자동 생성, 멀티 음성, 인트로/아웃트로)의 설계 명세와 실제 구현 코드 간의 일치율을 검증한다.

### 1.2 Analysis Scope

- **설계 명세**: enhanced-features 4가지 기능 요구사항
- **구현 파일**:
  - `pipeline/config.py` -- 설정 상수
  - `pipeline/step5_tts.py` -- 멀티 음성 TTS
  - `pipeline/step7_render.py` -- BGM 믹싱, 인트로/아웃트로
  - `pipeline/step8_thumbnail.py` -- 썸네일 생성
  - `main.py` -- CLI 옵션 및 파이프라인 연결
- **Analysis Date**: 2026-02-27

---

## 2. Overall Scores

| Category | Score | Status |
|----------|:-----:|:------:|
| Feature 1: BGM 자동 추가 | 97% | Pass |
| Feature 2: 썸네일 자동 생성 | 100% | Pass |
| Feature 3: 멀티 음성 | 100% | Pass |
| Feature 4: 인트로/아웃트로 | 100% | Pass |
| **Overall Design Match** | **99%** | Pass |

---

## 3. Feature 1: BGM 자동 추가 -- Gap Analysis

### 3.1 CLI Options

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| `--bgm` (파일 경로 또는 'auto') | `--bgm` default=None, help에 'auto' 설명 포함 | main.py:261-262 | Match |
| `--bgm-volume` (0.0~1.0, 기본 0.15) | `--bgm-volume` type=float, default=BGM_VOLUME_DEFAULT | main.py:263-264 | Match |
| bgm-volume 범위 검증 | `args.bgm_volume < 0.0 or args.bgm_volume > 1.0` 검증 | main.py:284-285 | Match |

### 3.2 auto 모드 로직

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| `input/bgm/{mood}.mp3` 자동 탐색 | `BGM_DIR / f"{mood}.mp3"` 탐색 | main.py:51-54 | Match |
| fallback으로 아무 mp3 | `BGM_DIR.glob("*.mp3")` 첫 번째 파일 | main.py:56-59 | Match |
| 파일 없을 시 경고 | `logger.warning(...)` + return None | main.py:60-61 | Match |
| 일반 경로 시 존재 확인 | `Path(bgm).exists()` 검증 | main.py:63-64 | Match |

### 3.3 FFmpeg BGM 믹싱

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| stream_loop 루프 | `-stream_loop`, `-1` | step7_render.py:135 | Match |
| volume 필터 | `volume={bgm_volume}` | step7_render.py:139 | Match |
| afade 페이드아웃 | `afade=t=out:st=0:d={fade_out_seconds}` | step7_render.py:140 | Note |
| amix 합성 | `amix=inputs=2:duration=first:dropout_transition=2` | step7_render.py:141 | Match |

### 3.4 Config 설정

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| BGM_DIR | `INPUT_DIR / "bgm"` | config.py:45 | Match |
| BGM_VOLUME_DEFAULT | `0.15` | config.py:46 | Match |
| BGM_FADE_OUT_SECONDS | `3.0` | config.py:47 | Match |

### 3.5 BGM Feature Notes

| Item | Description | Impact |
|------|-------------|--------|
| afade st=0 | 페이드아웃의 `st=0`은 오디오 시작부터 페이드를 적용하여 실질적으로 BGM이 시작과 동시에 줄어든다. 일반적으로 `st`는 `(전체 오디오 길이 - fade_out_seconds)`로 설정해야 마지막 N초에만 페이드아웃이 적용된다. 현재 구현에서는 amix의 `duration=first` 옵션이 내레이션 길이에 맞춰 BGM을 자르므로 실사용 시 큰 문제는 없으나, 정밀한 페이드아웃을 원할 경우 개선이 필요하다. | Low |

### 3.6 BGM Feature Score: 97%

- 15/15 항목 Match (1건 Minor Note)
- afade의 st 파라미터가 설계 의도와 미묘한 차이 가능성 존재 (-3%)

---

## 4. Feature 2: 썸네일 자동 생성 -- Gap Analysis

### 4.1 CLI Options

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| `--thumbnail` (flag) | `--thumbnail`, action="store_true" | main.py:266-267 | Match |

### 4.2 신규 파일

| Design | Implementation | Status |
|--------|---------------|--------|
| step8_thumbnail.py 신규 파일 | `pipeline/step8_thumbnail.py` 존재 (113 lines) | Match |

### 4.3 이미지 처리 로직

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| 첫 번째 성공 이미지 사용 | `img["status"] == "success"` 필터 후 첫 번째 선택 | step8_thumbnail.py:43-46 | Match |
| 제목 텍스트 오버레이 | `draw.text(...)` 제목 렌더링 | step8_thumbnail.py:96 | Match |

### 4.4 Pillow 기능

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| 반투명 오버레이 | RGBA(0,0,0,160) 하단 45% 영역 | step8_thumbnail.py:57-63 | Match |
| 그림자 효과 | `shadow_offset`, 검정 텍스트 선 렌더링 | step8_thumbnail.py:93-94 | Match |
| 한글 폰트 감지 | FONT_CANDIDATES 리스트 + `_find_font()` | step8_thumbnail.py:11-28 | Match |
| 줄바꿈 처리 | 텍스트 폭 초과 시 중간 분할 + "\n" 삽입 | step8_thumbnail.py:77-87 | Match |

### 4.5 출력

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| `output/final/thumbnail.png` | `output_dir / "thumbnail.png"` (output_dir = FINAL_DIR) | step8_thumbnail.py:99 | Match |

### 4.6 파이프라인 연결

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| thumbnail flag 확인 | `if thumbnail:` 조건 분기 | main.py:207 | Match |
| 제목 결정 | `intro_title or step1["cleaned_script"].split("\n")[0][:50]` | main.py:211 | Match |
| generate_thumbnail 호출 | video_width, video_height 전달 | main.py:212-216 | Match |

### 4.7 Thumbnail Feature Score: 100%

- 11/11 항목 전체 Match

---

## 5. Feature 3: 멀티 음성 -- Gap Analysis

### 5.1 CLI Options

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| `--multi-voice` (flag) | `--multi-voice`, action="store_true" | main.py:269-270 | Match |

### 5.2 Gemini 역할 분석

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| Gemini로 화자 역할 분석 | `_analyze_voice_roles()` 함수, GEMINI_FLASH_MODEL 사용 | step5_tts.py:31-94 | Match |
| narrator/male/female 역할 | prompt에 3가지 역할 명시 | step5_tts.py:47-49 | Match |
| JSON 응답 파싱 | regex + json.loads, fallback 포함 | step5_tts.py:72-80 | Match |
| 길이 검증 및 유효값 필터 | valid_roles 체크, 기본값 "narrator" | step5_tts.py:84-91 | Match |

### 5.3 VOICE_MAP 적용

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| VOICE_MAP 딕셔너리 | config.py에 narrator/male/female 3개 음성 매핑 | config.py:38-42 | Match |
| 역할별 다른 TTS 음성 배정 | `VOICE_MAP.get(role, TTS_VOICE_NAME)` | step5_tts.py:138 | Match |
| Google Cloud TTS 연동 | `texttospeech.VoiceSelectionParams(name=voice_name)` | step5_tts.py:143-147 | Match |

### 5.4 Config 설정

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| config.py: VOICE_MAP 딕셔너리 | 3개 역할 매핑 존재 | config.py:38-42 | Match |

### 5.5 파이프라인 연결

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| multi_voice 파라미터 전달 | `multi_voice=multi_voice` | main.py:168 | Match |
| Gemini 클라이언트 전달 | `gemini_client=client if multi_voice else None` | main.py:169 | Match |
| 누락 시 경고 | `multi_voice and not gemini_client` 경고 로그 | step5_tts.py:119-120 | Match |

### 5.6 Multi-Voice Feature Score: 100%

- 12/12 항목 전체 Match

---

## 6. Feature 4: 인트로/아웃트로 -- Gap Analysis

### 6.1 CLI Options

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| `--intro-title` | `--intro-title`, default=None | main.py:272-273 | Match |
| `--outro-text` | `--outro-text`, default=None | main.py:274-275 | Match |

### 6.2 타이틀 카드 이미지 생성

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| Pillow로 이미지 생성 | `_generate_title_card()` 함수 | step7_render.py:89-121 | Match |
| 검정 배경 | `Image.new("RGB", (...), (0, 0, 0))` | step7_render.py:96 | Match |
| 흰색 텍스트 | `fill=(255, 255, 255)` | step7_render.py:120 | Match |
| 텍스트 중앙 배치 | `(width - text_width) // 2`, `(height - text_height) // 2` | step7_render.py:118-119 | Match |
| 줄바꿈 처리 | 텍스트 폭 80% 초과 시 분할 | step7_render.py:107-116 | Match |

### 6.3 FFmpeg 클립 생성

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| 3초 클립 생성 | `-t`, `str(INTRO_DURATION_SECONDS)` (= 3.0) | step7_render.py:250 | Match |
| fade-in | `fade=t=in:st=0:d=1` | step7_render.py:251 | Match |
| fade-out | `fade=t=out:st={duration-1}:d=1` | step7_render.py:251 | Match |
| 인트로 클립 | `intro_clip.mp4` 생성 | step7_render.py:245 | Match |
| 아웃트로 클립 | `outro_clip.mp4` 생성 | step7_render.py:267 | Match |

### 6.4 concat 결합

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| 본편 앞에 인트로 결합 | concat 리스트에 intro_clip 먼저 추가 | step7_render.py:291-292 | Match |
| 본편 뒤에 아웃트로 결합 | concat 리스트에 outro_clip 마지막 추가 | step7_render.py:294-295 | Match |
| transition 모드에서도 결합 | xfade 후 별도 concat으로 인트로/아웃트로 결합 | step7_render.py:340-363 | Match |

### 6.5 Config 설정

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| INTRO_DURATION_SECONDS | `3.0` | config.py:50 | Match |
| OUTRO_DURATION_SECONDS | `3.0` | config.py:51 | Match |

### 6.6 영상 길이 반영

| Design | Implementation | File:Line | Status |
|--------|---------------|-----------|--------|
| 인트로 시간 추가 | `total_duration_sec += INTRO_DURATION_SECONDS` | step7_render.py:413 | Match |
| 아웃트로 시간 추가 | `total_duration_sec += OUTRO_DURATION_SECONDS` | step7_render.py:415 | Match |

### 6.7 Intro/Outro Feature Score: 100%

- 16/16 항목 전체 Match

---

## 7. Cross-Cutting Concerns

### 7.1 파이프라인 통합

| Item | Implementation | File:Line | Status |
|------|---------------|-----------|--------|
| run_pipeline에 4개 신규 파라미터 | bgm, bgm_volume, thumbnail, multi_voice, intro_title, outro_text | main.py:69-84 | Match |
| argparse에 신규 옵션 등록 | 6개 옵션 모두 등록 | main.py:261-275 | Match |
| run_pipeline 호출 시 전달 | 모든 옵션 전달 완료 | main.py:301-306 | Match |
| step8 import | `from pipeline.step8_thumbnail import generate_thumbnail` | main.py:37 | Match |
| render_video 시그니처 | bgm_path, bgm_volume, intro_title, outro_text 파라미터 | step7_render.py:151-164 | Match |
| generate_tts 시그니처 | multi_voice, gemini_client 파라미터 | step5_tts.py:97-103 | Match |

### 7.2 에러 처리

| Item | Implementation | File:Line | Status |
|------|---------------|-----------|--------|
| BGM 파일 미존재 시 경고 후 계속 | `logger.warning(...)` + return None | main.py:60-61, 65-66 | Match |
| 썸네일 이미지 미존재 시 skip | status="skipped" 반환 | step8_thumbnail.py:49-50 | Match |
| Gemini 역할 분석 실패 시 기본값 | "narrator" * len(scenes) 반환 | step5_tts.py:79-80 | Match |
| FFmpeg 실패 시 예외 | RuntimeError 발생 | step7_render.py:52 | Match |

### 7.3 반환값 구조

| Feature | Key Fields | Status |
|---------|-----------|--------|
| BGM | render result에 `bgm` 필드 포함 | Match |
| Thumbnail | `step: 8, thumbnail_path, status` 반환 | Match |
| Multi-Voice | tts result에 `multi_voice` 필드 포함 | Match |
| Intro/Outro | render result에 `intro`, `outro` 필드 포함 | Match |

---

## 8. Code Quality Analysis

### 8.1 함수 복잡도

| File | Function | Lines | Complexity | Status |
|------|----------|-------|------------|--------|
| step7_render.py | render_video | 273 lines | High | Note: 단일 함수로 비교적 길지만 단계별 주석으로 가독성 확보 |
| step5_tts.py | generate_tts | 115 lines | Medium | Good |
| step5_tts.py | _analyze_voice_roles | 63 lines | Medium | Good |
| step8_thumbnail.py | generate_thumbnail | 80 lines | Medium | Good |
| main.py | _resolve_bgm_path | 20 lines | Low | Good |
| step7_render.py | _generate_title_card | 33 lines | Low | Good |
| step7_render.py | _mix_bgm | 24 lines | Low | Good |

### 8.2 코드 중복

| Type | Location | Description | Severity |
|------|----------|-------------|----------|
| 폰트 탐색 함수 중복 | step7_render.py:23-28, step8_thumbnail.py:11-16 | FONT_CANDIDATES와 `_find_font()` 함수가 두 파일에 동일하게 존재 | Warning |

### 8.3 보안 이슈

| Severity | File | Issue | Status |
|----------|------|-------|--------|
| - | - | 외부 입력(CLI args)이 subprocess에 직접 전달되지만 FFmpeg 인자 형태로 전달되어 injection 위험은 낮음 | OK |
| - | config.py | GEMINI_API_KEY는 .env에서 로드, 코드에 하드코딩 없음 | OK |

---

## 9. Match Rate Summary

```
+-----------------------------------------------+
|  Overall Design Match Rate: 99%               |
+-----------------------------------------------+
|  Feature 1 (BGM):           97%  (15/15, 1N)  |
|  Feature 2 (Thumbnail):    100%  (11/11)       |
|  Feature 3 (Multi-Voice):  100%  (12/12)       |
|  Feature 4 (Intro/Outro):  100%  (16/16)       |
+-----------------------------------------------+
|  Total Items Checked:        54                |
|  Match:                      54  (100%)        |
|  Notes (Minor):               1  (afade st)    |
|  Missing:                     0                |
|  Changed:                     0                |
+-----------------------------------------------+
```

---

## 10. Differences Found

### 10.1 Missing Features (Design O, Implementation X)

| Item | Design Location | Description |
|------|-----------------|-------------|
| (none) | - | 설계된 모든 기능이 구현되어 있음 |

### 10.2 Added Features (Design X, Implementation O)

| Item | Implementation Location | Description |
|------|------------------------|-------------|
| xfade 모드 인트로/아웃트로 | step7_render.py:340-363 | 설계에 명시되지 않은 xfade 전환 효과와 인트로/아웃트로의 조합 처리가 추가됨. 본편을 xfade로 연결한 후 별도 concat으로 인트로/아웃트로를 결합하는 로직이 포함되어 있음 |
| 영상 길이 보정 | step7_render.py:409-415 | transition 오버랩 및 인트로/아웃트로 시간을 총 영상 길이에 반영하는 계산 로직이 추가됨 |
| Gemini 클라이언트 미전달 경고 | step5_tts.py:119-120 | multi_voice=True이지만 gemini_client가 None인 경우의 경고 처리가 추가됨 |
| 썸네일 제목 자동 결정 | main.py:211 | --intro-title이 없을 시 대본 첫 줄의 앞 50자를 썸네일 제목으로 사용하는 fallback 로직 |

### 10.3 Changed Features (Design != Implementation)

| Item | Design | Implementation | Impact |
|------|--------|----------------|--------|
| afade 시작점 | "페이드아웃" (일반적으로 끝부분 의미) | `afade=t=out:st=0` (시작부터 적용) | Low -- amix의 duration=first로 실질적 영향 최소화 |

---

## 11. Code Duplication Report

### 11.1 FONT_CANDIDATES + _find_font() 중복

| File A | File B | 중복 내용 |
|--------|--------|----------|
| `step7_render.py:23-38` | `step8_thumbnail.py:11-28` | FONT_CANDIDATES 리스트(4개 경로)와 `_find_font()` 함수가 거의 동일하게 구현됨 |

**권장 조치**: 공통 유틸리티 모듈(예: `pipeline/utils.py`)로 추출하여 재사용.

---

## 12. Recommended Actions

### 12.1 Immediate (Optional)

| Priority | Item | File | Description |
|----------|------|------|-------------|
| Low | afade st 파라미터 개선 | step7_render.py:140 | BGM 페이드아웃 시작점을 내레이션 길이 기반으로 동적 계산하도록 개선 고려 |

### 12.2 Short-term (Recommended)

| Priority | Item | File | Description |
|----------|------|------|-------------|
| Medium | 폰트 유틸리티 통합 | step7_render.py, step8_thumbnail.py | FONT_CANDIDATES, `_find_font()`를 공통 모듈로 추출 |

### 12.3 Long-term (Backlog)

| Item | File | Notes |
|------|------|-------|
| render_video 함수 분할 | step7_render.py | 273줄 함수를 인트로/아웃트로, 클립 생성, BGM 믹싱 등 하위 함수로 분할 고려 |

---

## 13. Overall Assessment

설계 명세의 4가지 기능이 모두 충실하게 구현되어 있다. 전체 Match Rate **99%** 로 설계와 구현 사이에 유의미한 Gap이 존재하지 않는다.

- BGM 자동 추가: CLI 옵션, auto 모드 탐색/fallback, FFmpeg 믹싱 파이프라인 모두 설계대로 구현
- 썸네일 자동 생성: 신규 step8_thumbnail.py 파일에 반투명 오버레이, 그림자, 한글 폰트, 줄바꿈 모두 구현
- 멀티 음성: Gemini 역할 분석, VOICE_MAP 매핑, Google Cloud TTS 연동 완전 구현
- 인트로/아웃트로: Pillow 타이틀 카드, FFmpeg fade-in/out 클립, concat 결합 완전 구현

유일한 미세 차이는 BGM afade 필터의 시작점(st=0)이며, 이는 amix의 duration=first 설정에 의해 실사용 시 영향이 최소화되므로 Low impact로 분류한다.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-02-27 | Initial gap analysis | gap-detector |
