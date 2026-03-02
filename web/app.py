"""Flask 웹 애플리케이션 — 영상 제작 자동화 파이프라인 웹 UI

라우트:
    GET  /                          메인 UI 페이지
    POST /api/prepare-script        대본 준비 (AI 생성 or 파일 업로드) → 텍스트 반환
    POST /api/run                   파이프라인 실행 시작 (job_id 반환)
    GET  /api/progress/<id>         SSE 실시간 진행 스트림
    GET  /api/result/<id>           최종 결과 JSON
    GET  /output/<path>             출력 파일 서빙
"""

from __future__ import annotations

import json
import os
import signal
import time
import uuid
from pathlib import Path
from queue import Empty

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

from pipeline.config import INPUT_DIR, OUTPUT_DIR
from web.runner import get_job, is_running, prepare_script, start_pipeline
from web.settings_manager import (
    get_api_key,
    get_settings_status,
    load_settings,
    mask_key,
    save_settings,
    REQUIRED_KEYS,
    OPTIONAL_KEYS,
)

app = Flask(
    __name__,
    template_folder=str(Path(__file__).parent / "templates"),
    static_folder=str(Path(__file__).parent / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100MB


UPLOAD_DIR = INPUT_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/prepare-script", methods=["POST"])
def api_prepare_script():
    """대본 준비: AI 생성 또는 파일 업로드 후 텍스트 반환."""
    source_type = request.form.get("source_type", "ai")
    params = {"source_type": source_type}

    if source_type == "file":
        file = request.files.get("script_file")
        if not file or not file.filename:
            return jsonify({"error": "대본 파일을 업로드해주세요."}), 400
        tmp_id = uuid.uuid4().hex[:8]
        upload_dir = UPLOAD_DIR / tmp_id
        upload_dir.mkdir(parents=True, exist_ok=True)
        file_path = upload_dir / file.filename
        file.save(str(file_path))
        params["script_path"] = str(file_path)
    else:
        topic = request.form.get("topic", "").strip()
        if not topic:
            return jsonify({"error": "대본 생성 주제를 입력해주세요."}), 400
        params["topic"] = topic
        params["script_length"] = request.form.get("script_length", "medium")
        params["script_tone"] = request.form.get("script_tone", "storytelling")

    try:
        result = prepare_script(params)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/run", methods=["POST"])
def api_run():
    """파이프라인 실행 시작. 대본 텍스트는 리뷰 후 전달됨."""
    if is_running():
        return jsonify({"error": "이미 실행 중인 작업이 있습니다."}), 409

    job_id = uuid.uuid4().hex[:12]

    # 대본 텍스트를 파일로 저장
    script_text = request.form.get("script_text", "").strip()
    if not script_text:
        return jsonify({"error": "대본 텍스트가 필요합니다."}), 400

    upload_dir = UPLOAD_DIR / job_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    script_file = upload_dir / "script.txt"
    script_file.write_text(script_text, encoding="utf-8")

    # 파이프라인 파라미터 구성
    params = {"script_path": str(script_file)}

    # 영상 설정
    params["aspect_ratio"] = request.form.get("aspect_ratio", "16:9")
    params["mood"] = request.form.get("mood", "cinematic")
    params["style"] = request.form.get("style", "photorealistic")
    params["duration"] = int(request.form.get("duration", 0))

    # 오디오 설정
    speed_val = request.form.get("speed", "0")
    params["speed"] = float(speed_val) if speed_val else 0.0
    voice_mode = request.form.get("voice_mode", "single")
    params["multi_voice"] = (voice_mode == "multi")
    params["voice_name"] = request.form.get("voice_name", "ko-KR-Chirp3-HD-Charon")
    bgm_val = request.form.get("bgm", "").strip()
    params["bgm"] = bgm_val if bgm_val else None
    bgm_vol = request.form.get("bgm_volume", "0.15")
    params["bgm_volume"] = float(bgm_vol) if bgm_vol else 0.15

    # 효과 설정
    params["transition"] = request.form.get("transition", "none")
    td = request.form.get("transition_duration", "0.5")
    params["transition_duration"] = float(td) if td else 0.5
    params["ken_burns"] = request.form.get("ken_burns") == "on"
    params["ken_burns_mode"] = request.form.get("ken_burns_mode", "random")

    # 자막 설정
    params["sub_font"] = request.form.get("sub_font", "AppleSDGothicNeo")
    params["sub_size"] = request.form.get("sub_size", "24")
    params["sub_color"] = request.form.get("sub_color", "#FFFFFF")
    params["sub_position"] = request.form.get("sub_position", "bottom")
    params["sub_bg"] = request.form.get("sub_bg", "#00000080")

    # 추가 옵션
    params["thumbnail"] = request.form.get("thumbnail") == "on"
    params["intro_title"] = request.form.get("intro_title", "").strip() or None
    params["outro_text"] = request.form.get("outro_text", "").strip() or None

    # 배경 소스
    params["bg_source"] = request.form.get("bg_source", "ai_image")

    # 캐릭터 이미지
    char_file = request.files.get("character_file")
    if char_file and char_file.filename:
        char_path = upload_dir / char_file.filename
        char_file.save(str(char_path))
        params["character"] = str(char_path)

    # 캐릭터 모드 (integrated / pip)
    params["character_mode"] = request.form.get("character_mode", "integrated")
    params["pip_position"] = request.form.get("pip_position", "bottom-right")

    start_pipeline(job_id, params)
    return jsonify({"job_id": job_id})


@app.route("/api/progress/<job_id>")
def api_progress(job_id: str):
    """SSE 실시간 진행 스트림."""
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "작업을 찾을 수 없습니다."}), 404

    def generate():
        queue = job["queue"]
        while True:
            try:
                event = queue.get(timeout=30)
                event_type = event.pop("type", "log")
                data = json.dumps(event, ensure_ascii=False)
                yield f"event: {event_type}\ndata: {data}\n\n"

                if event_type in ("pipeline_complete", "pipeline_error"):
                    break
            except Empty:
                # Keepalive
                yield f": keepalive {time.time()}\n\n"

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.route("/api/result/<job_id>")
def api_result(job_id: str):
    """최종 결과 JSON."""
    job = get_job(job_id)
    if not job:
        return jsonify({"error": "작업을 찾을 수 없습니다."}), 404

    return jsonify({
        "status": job["status"],
        "output_file": job.get("output_file"),
        "thumbnail_file": job.get("thumbnail_file"),
        "error": job.get("error"),
    })


@app.route("/api/settings", methods=["GET"])
def api_settings_get():
    """현재 설정 조회 (키값 마스킹)."""
    all_keys = REQUIRED_KEYS + OPTIONAL_KEYS
    result = {}
    for key in all_keys:
        val = get_api_key(key)
        result[key] = mask_key(val) if val else ""
    return jsonify(result)


@app.route("/api/settings", methods=["POST"])
def api_settings_save():
    """설정 저장."""
    data = request.get_json(silent=True) or {}
    # 마스킹된 값(변경 안 한 필드)은 저장하지 않음
    clean = {}
    for key in REQUIRED_KEYS + OPTIONAL_KEYS:
        val = data.get(key, "")
        if val and not val.startswith("*"):
            clean[key] = val.strip()
    save_settings(clean)
    return jsonify({"ok": True})


@app.route("/api/settings/status")
def api_settings_status():
    """필수 키 설정 여부 확인."""
    return jsonify(get_settings_status())


@app.route("/api/shutdown", methods=["POST"])
def api_shutdown():
    """앱 종료."""
    os.kill(os.getpid(), signal.SIGTERM)
    return jsonify({"ok": True})


@app.route("/output/<path:filepath>")
def serve_output(filepath: str):
    """출력 파일 서빙 (영상, 썸네일 등)."""
    return send_from_directory(str(OUTPUT_DIR), filepath)
