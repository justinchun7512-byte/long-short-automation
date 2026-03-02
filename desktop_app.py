"""데스크톱 런처.

Flask 서버를 백그라운드 스레드로 실행하고,
pywebview 윈도우 또는 브라우저에서 접속합니다.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time


def find_free_port(start: int = 5000, end: int = 5099) -> int:
    """start~end 범위에서 사용 가능한 포트 반환."""
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"사용 가능한 포트를 찾을 수 없습니다 ({start}-{end})")


def wait_for_server(port: int, timeout: float = 15.0) -> None:
    """서버가 응답할 때까지 대기."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"서버가 {timeout}초 내에 시작되지 않았습니다")


def start_server(port: int) -> None:
    """Flask 서버를 현재 스레드에서 실행."""
    from web.app import app
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


def _is_app_bundle() -> bool:
    """macOS .app 번들에서 실행 중인지 확인."""
    return os.environ.get("LAUNCHED_FROM_APP") == "1"


def open_browser(url: str) -> None:
    """macOS에서 기본 브라우저로 URL 열기."""
    if sys.platform == "darwin":
        subprocess.Popen(["open", url])
    else:
        import webbrowser
        webbrowser.open(url)


def main() -> None:
    port = find_free_port()

    # Flask 서버를 데몬 스레드로 시작
    server_thread = threading.Thread(target=start_server, args=(port,), daemon=True)
    server_thread.start()

    # 서버 준비 대기
    wait_for_server(port)

    url = f"http://127.0.0.1:{port}"

    # .app 번들에서 실행 시 → 브라우저 모드 (pywebview는 .app에서 윈도우 표시 불안정)
    if _is_app_bundle():
        open_browser(url)
        try:
            server_thread.join()
        except KeyboardInterrupt:
            pass
        return

    # 터미널에서 직접 실행 시 → pywebview 네이티브 윈도우 시도
    try:
        import webview
        webview.create_window(
            "영상 제작 자동화",
            url,
            width=1400,
            height=900,
            min_size=(1024, 700),
        )
        webview.start()
    except Exception:
        # pywebview 실패 시 브라우저 폴백
        open_browser(url)
        try:
            server_thread.join()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
