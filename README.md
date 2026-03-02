# 영상제작자동화 (Long/Short Video Automation)

AI 기반 한국어 영상 자동 제작 파이프라인. 주제만 입력하면 대본 생성부터 이미지, TTS, 자막, 최종 MP4 렌더링까지 자동으로 처리합니다.

## 주요 기능

- **AI 대본 생성** — Gemini API로 주제 기반 자막/내레이션 대본 자동 작성
- **이미지 생성/검색** — Gemini 이미지 생성 또는 Pexels 비디오 검색
- **TTS 음성 합성** — Google Cloud TTS (다중 화자 지원)
- **자막 생성** — ASS 포맷 자막 자동 생성 (스타일 커스터마이징)
- **영상 렌더링** — FFmpeg로 최종 MP4 합성 (전환 효과, Ken Burns, BGM)
- **썸네일 생성** — 자동 썸네일 이미지 생성
- **웹 UI** — Flask 기반 실시간 진행 상황 표시 (SSE)
- **Electron 데스크톱 앱** — macOS .dmg 설치 패키지 지원

## 파이프라인 구조

```
Step 0: AI 대본 생성 (Gemini)
Step 1: 대본 파싱
Step 2: 장면 분할
Step 3: 이미지 프롬프트 생성
Step 4: 이미지/비디오 생성 (Gemini / Pexels)
Step 4b: 아바타 합성 (선택)
Step 5: TTS 음성 합성 (Google Cloud)
Step 6: 자막 생성 (ASS)
Step 7: 최종 렌더링 (FFmpeg)
Step 8: 썸네일 생성
```

## 프로젝트 구조

```
├── run_web.py              # 웹 UI 진입점
├── requirements.txt        # Python 의존성
├── pipeline/               # 8단계 파이프라인 모듈
│   ├── config.py           # 중앙 설정 (API 키, 모델, 경로)
│   ├── step0_script_gen.py # AI 대본 생성
│   ├── step1_script.py     # 대본 파싱
│   ├── step2_split.py      # 장면 분할
│   ├── step3_image_prompt.py # 이미지 프롬프트
│   ├── step4_image_gen.py  # 이미지 생성
│   ├── step4_video_fetch.py # Pexels 비디오 검색
│   ├── step4b_avatar.py    # 아바타 합성
│   ├── step5_tts.py        # TTS 음성 합성
│   ├── step6_subtitle.py   # 자막 생성
│   ├── step7_render.py     # FFmpeg 렌더링
│   └── step8_thumbnail.py  # 썸네일 생성
├── web/                    # Flask 웹 UI
│   ├── app.py              # 라우트 (SSE 실시간 진행)
│   ├── runner.py           # 파이프라인 실행 로직
│   ├── settings_manager.py # API 키 관리 (settings.json)
│   ├── templates/          # HTML 템플릿
│   └── static/             # CSS, JS
├── electron/               # Electron 데스크톱 앱
│   ├── main.js             # 메인 프로세스
│   ├── preload.js          # 프리로드 스크립트
│   ├── setup.html          # 패키지 설치 UI
│   ├── assets/icon.icns    # macOS 앱 아이콘
│   └── package.json        # Electron + electron-builder 설정
├── input/                  # 입력 파일 (대본, BGM 등)
└── output/                 # 출력 파일 (자동 생성)
```

## 시작하기

### 사전 요구 사항

- **Python 3.9+**
- **FFmpeg** — `brew install ffmpeg`
- **API 키**:
  - [Google Gemini API Key](https://aistudio.google.com/apikey)
  - [Pexels API Key](https://www.pexels.com/api/) (비디오 검색용, 선택)
  - [Google Cloud TTS](https://console.cloud.google.com/) 서비스 계정 (선택)

### 설치 및 실행

```bash
# 1. 저장소 클론
git clone https://github.com/justinchun7512-byte/long-short-automation.git
cd long-short-automation

# 2. Python 패키지 설치
pip install -r requirements.txt

# 3. 웹 UI 실행
python run_web.py

# 브라우저에서 http://127.0.0.1:5000 접속
```

웹 UI의 설정 모달에서 API 키를 입력하면 `settings.json`에 저장됩니다.

### Electron 데스크톱 앱 실행 (개발 모드)

```bash
cd electron
npm install
npm start
```

### .dmg 빌드 (macOS 배포)

```bash
cd electron
npm run dist:mac
# → electron/dist/영상제작자동화-1.0.0-arm64.dmg 생성
```

빌드된 .dmg를 열어 `/Applications`에 드래그하면 설치됩니다.

## 데스크톱 앱 아키텍처

```
┌─────────────────────────────────────────┐
│  Electron (main.js)                     │
│  ├── Python 확인 → 패키지 자동 설치     │
│  ├── Flask 서버 실행 (랜덤 포트)        │
│  └── BrowserWindow로 웹 UI 표시         │
└─────────────────────────────────────────┘

패키지 모드 (.dmg 설치 후):
  읽기 전용: .app/Contents/Resources/  ← web/, pipeline/, run_web.py
  쓰기 가능: ~/Library/Application Support/영상제작자동화/
             ├── settings.json   (API 키)
             ├── output/         (생성된 영상)
             └── input/          (업로드 파일)
```

## 영상 옵션

| 옵션 | 설명 | 기본값 |
|------|------|--------|
| 화면비 | 16:9, 9:16, 1:1, 4:3 | 16:9 |
| 전환 효과 | fade, dissolve, slide, wipe 등 | none |
| Ken Burns | zoom-in/out, pan-left/right | - |
| BGM | 배경 음악 (input/bgm/) | 볼륨 15% |
| 자막 | 폰트, 크기, 색상, 위치 커스터마이징 | AppleSDGothicNeo |
| TTS 음성 | 다중 화자 지원 (내레이터, 남성, 여성) | Charon |
| PIP | 화면 속 화면 오버레이 | - |
| 인트로/아웃로 | 3초 기본 | 3초 |

## 기술 스택

- **Backend**: Python, Flask, SSE
- **AI**: Google Gemini (대본/이미지), Google Cloud TTS
- **미디어**: FFmpeg, Pillow, pydub
- **Desktop**: Electron, electron-builder
- **비디오 검색**: Pexels API

## 라이선스

MIT
