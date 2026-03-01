# 영상 파이프라인 — 4대 강화 기능

> **Feature**: enhanced-features
> **Created**: 2026-02-27

## 1. BGM 자동 추가

무료/상업용 가능 음원만 사용. 사용자가 직접 BGM 파일을 제공하거나 mood 기반 자동 매칭.

```bash
python main.py input/script.txt --bgm input/bgm/calm.mp3
python main.py input/script.txt --bgm auto --bgm-volume 0.2
```

| 옵션 | 설명 | 기본값 |
|------|------|--------|
| `--bgm` | BGM 파일 경로 또는 `auto` | 없음 |
| `--bgm-volume` | BGM 볼륨 (0.0~1.0) | `0.15` |

- `auto` 모드: `input/bgm/` 디렉토리에서 현재 `--mood`에 매칭되는 파일 자동 선택
- 디렉토리 구조: `input/bgm/{mood}.mp3` (bright.mp3, dark.mp3, warm.mp3 등)
- FFmpeg `amix` 필터로 내레이션과 믹싱, BGM은 영상 길이에 맞춰 루프/페이드아웃
- 수정 파일: `config.py`, `step7_render.py`, `main.py`

## 2. 썸네일 자동 생성

첫 번째 장면 이미지 + 제목 텍스트로 썸네일 생성.

```bash
python main.py input/script.txt --thumbnail
python main.py input/script.txt --thumbnail --intro-title "AI 시대의 미래"
```

| 옵션 | 설명 | 기본값 |
|------|------|--------|
| `--thumbnail` | 썸네일 생성 활성화 (플래그) | False |

- Pillow로 첫 번째 장면 이미지에 제목 텍스트 오버레이
- 제목: `--intro-title` 값 사용, 없으면 대본 첫 줄
- 출력: `output/final/thumbnail.png`
- 신규 파일: `pipeline/step8_thumbnail.py`
- 수정 파일: `main.py`

## 3. 멀티 음성 지원

장면별 역할(내레이터/남성/여성)을 Gemini로 분석, 다른 TTS 음성 자동 배정.

```bash
python main.py input/script.txt --multi-voice
```

| 옵션 | 설명 | 기본값 |
|------|------|--------|
| `--multi-voice` | 멀티 음성 활성화 (플래그) | False |

- Gemini로 각 장면 텍스트의 화자 역할 분석 (narrator/male/female)
- Google Cloud TTS 음성 매핑:
  - narrator: ko-KR-Chirp3-HD-Charon (기존)
  - male: ko-KR-Neural2-C
  - female: ko-KR-Neural2-A
- 수정 파일: `config.py`, `step5_tts.py`, `main.py`

## 4. 인트로/아웃트로 추가

영상 시작에 타이틀 카드, 끝에 엔딩 크레딧 자동 삽입.

```bash
python main.py input/script.txt --intro-title "AI의 미래" --outro-text "시청해 주셔서 감사합니다"
```

| 옵션 | 설명 | 기본값 |
|------|------|--------|
| `--intro-title` | 인트로 타이틀 텍스트 | 없음 |
| `--outro-text` | 아웃트로 텍스트 | 없음 |

- Pillow로 타이틀/엔딩 카드 이미지 생성 (검정 배경 + 흰색 텍스트)
- 3초 클립으로 변환 후 영상 앞/뒤에 연결
- 인트로에 fade-in, 아웃트로에 fade-out 자동 적용
- 수정 파일: `step7_render.py`, `main.py`

## 수정 파일 요약

| 파일 | 변경 |
|------|------|
| `pipeline/config.py` | VOICE_MAP, BGM 설정 추가 |
| `pipeline/step5_tts.py` | 멀티 음성 지원 |
| `pipeline/step7_render.py` | BGM 믹싱, 인트로/아웃트로 |
| `pipeline/step8_thumbnail.py` | 신규 — 썸네일 생성 |
| `main.py` | CLI 옵션 7개 추가 |
