"""영상 제작 자동화 — 웹 UI 진입점

사용법:
    python run_web.py
    python run_web.py --port 8080
    python run_web.py --host 0.0.0.0 --port 5000
"""

import argparse
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)

from web.app import app


def main():
    parser = argparse.ArgumentParser(description="영상 제작 자동화 웹 UI")
    parser.add_argument("--host", default="127.0.0.1", help="호스트 (기본: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="포트 (기본: 5000)")
    parser.add_argument("--debug", action="store_true", help="디버그 모드")
    args = parser.parse_args()

    print(f"\n  영상 제작 자동화 웹 UI")
    print(f"  http://{args.host}:{args.port}\n")

    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
