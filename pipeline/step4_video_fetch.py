"""Step 4 (대안): Pexels 스톡 영상 검색 및 다운로드

AI 이미지 생성 대신 Pexels API를 사용하여 장면별 스톡 영상을 다운로드한다.
Gemini를 활용하여 장면 내용에 맞는 영문 검색어를 생성한다.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import requests

from pipeline.config import GEMINI_FLASH_MODEL, PEXELS_API_KEY

logger = logging.getLogger(__name__)

PEXELS_API_BASE = "https://api.pexels.com/videos/search"


def _generate_search_queries(scenes: list[dict], image_prompts: list[dict], client) -> dict[int, list[str]]:
    """Gemini로 각 장면에 적합한 Pexels 영문 검색어를 일괄 생성한다.

    Returns:
        {scene_id: ["primary query", "fallback query"], ...}
    """
    scenes_data = []
    prompts_by_id = {p["scene_id"]: p for p in image_prompts}
    for s in scenes:
        sid = s["scene_id"]
        prompt = prompts_by_id.get(sid, {})
        scenes_data.append({
            "scene_id": sid,
            "narration": s.get("text", ""),
            "visual_hint": s.get("visual_hint", ""),
            "image_prompt": prompt.get("prompt", ""),
        })

    prompt = f"""\
You are a Pexels stock video search expert. For each scene, create the MOST RELEVANT English search queries.

## CRITICAL RULES
1. Read the Korean narration carefully and identify the MAIN SUBJECT/OBJECT being discussed.
2. Translate Korean nouns LITERALLY to English:
   - 가공육 → "processed meat"
   - 수박 → "watermelon"
   - 우주탐사 → "space exploration"
   - 건강한 식단 → "healthy food plate"
   - 소시지 → "sausage"
   - 혈관 → "blood vessel"
3. Focus on CONCRETE, VISIBLE objects and settings that can be filmed.
4. Use 2-3 specific English nouns. NO adjectives like "beautiful" or "amazing".
5. The query must describe what should be VISIBLE on screen while the narration plays.
6. Provide TWO queries: a specific primary query and a broader fallback query.

## BAD queries (too abstract, will return wrong videos):
- "health nutrition lifestyle" → too vague, returns random lifestyle videos
- "nature beauty" → too generic
- "food cooking" → too broad

## GOOD queries (specific, returns matching videos):
- "processed meat sausage factory" → shows actual processed meat
- "fresh watermelon slice" → shows the actual fruit
- "rocket launch space" → shows actual space imagery
- "blood cells microscope" → shows scientific imagery
- "forest hiking trail" → shows actual forest trail

## Scene Data
{json.dumps(scenes_data, ensure_ascii=False, indent=2)}

## Output (JSON only, no markdown code blocks)
{{"queries": [{{"scene_id": 1, "primary": "specific keywords", "fallback": "broader keyword"}}, ...]}}
"""

    try:
        response = client.models.generate_content(
            model=GEMINI_FLASH_MODEL,
            contents=prompt,
        )

        text = response.text.strip()
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            parsed = json.loads(match.group(1))
        elif text.startswith("{"):
            parsed = json.loads(text)
        else:
            raise ValueError("JSON 파싱 실패")

        result = {}
        for q in parsed.get("queries", []):
            sid = q["scene_id"]
            # primary + fallback 형식 지원
            if "primary" in q:
                result[sid] = [q["primary"], q.get("fallback", q["primary"])]
            else:
                # 레거시: 단일 query 필드
                result[sid] = [q.get("query", ""), q.get("query", "")]
        logger.info("Gemini 검색어 생성 완료: %s", result)
        return result

    except Exception as e:
        logger.warning("Gemini 검색어 생성 실패, 프롬프트 기반 폴백 사용: %s", e)
        return {}


def _fallback_search_query(image_prompt: dict) -> str:
    """Gemini 실패 시 프롬프트에서 영문 키워드를 추출하는 폴백."""
    prompt_text = image_prompt.get("prompt", "")

    english_words = re.findall(r"[a-zA-Z]+", prompt_text)
    if english_words:
        stop_words = {
            "photorealistic", "cinematic", "realistic", "style", "high",
            "quality", "detailed", "resolution", "render", "digital",
            "illustration", "painting", "art", "image", "photo",
            "scene", "shot", "view", "background", "anime", "watercolor",
            "the", "a", "an", "and", "or", "in", "on", "at", "of", "with",
            "is", "are", "was", "were", "be", "to", "for", "from", "by",
        }
        filtered = [w.lower() for w in english_words if w.lower() not in stop_words and len(w) > 2]
        if filtered:
            return " ".join(filtered[:4])

    return prompt_text[:50].strip()


def _search_pexels_video(query: str, orientation: str = "landscape") -> dict | None:
    """Pexels API로 영상을 검색하고 최적 HD 영상 정보를 반환한다."""
    headers = {"Authorization": PEXELS_API_KEY}
    params = {
        "query": query,
        "orientation": orientation,
        "per_page": 5,
        "size": "medium",
    }

    try:
        resp = requests.get(PEXELS_API_BASE, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error("Pexels API 호출 실패 (query=%s): %s", query, e)
        return None

    videos = data.get("videos", [])
    if not videos:
        logger.warning("Pexels 검색 결과 없음: %s", query)
        return None

    # 첫 번째 영상에서 HD 파일 선택
    video = videos[0]
    video_files = video.get("video_files", [])

    # HD (1280x720 이상) 우선, 없으면 가장 큰 파일
    best = None
    for vf in video_files:
        w = vf.get("width", 0)
        if w >= 1280 and vf.get("quality") == "hd":
            best = vf
            break
    if not best and video_files:
        best = max(video_files, key=lambda f: f.get("width", 0) * f.get("height", 0))

    if not best:
        return None

    return {
        "url": best["link"],
        "width": best.get("width", 1920),
        "height": best.get("height", 1080),
    }


def _download_video(url: str, output_path: Path) -> bool:
    """영상 파일을 스트리밍 다운로드한다."""
    try:
        with requests.get(url, stream=True, timeout=60) as resp:
            resp.raise_for_status()
            with open(output_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
        logger.info("영상 다운로드 완료: %s (%.1f MB)", output_path.name, output_path.stat().st_size / (1024 * 1024))
        return True
    except Exception as e:
        logger.error("영상 다운로드 실패 (%s): %s", output_path.name, e)
        return False


def fetch_pexels_videos(
    image_prompts: list[dict],
    output_dir: Path,
    orientation: str = "landscape",
    scenes: list[dict] | None = None,
    client=None,
) -> dict:
    """Pexels API로 장면별 스톡 영상을 검색하고 다운로드한다.

    Args:
        image_prompts: step3에서 생성된 이미지 프롬프트 목록
        output_dir: 영상 출력 디렉토리
        orientation: 영상 방향 (landscape/portrait)
        scenes: step2의 장면 목록 (Gemini 검색어 생성에 사용)
        client: Gemini 클라이언트 (검색어 생성에 사용)
    """
    if not PEXELS_API_KEY:
        raise ValueError("PEXELS_API_KEY가 .env에 설정되지 않았습니다.")

    logger.info("Pexels 스톡 영상 검색 시작 (%d개 장면)", len(image_prompts))
    output_dir.mkdir(parents=True, exist_ok=True)

    # Gemini로 검색어 생성
    gemini_queries = {}
    if client and scenes:
        gemini_queries = _generate_search_queries(scenes, image_prompts, client)

    prompts_by_id = {p["scene_id"]: p for p in image_prompts}
    generated_images = []

    for prompt_info in image_prompts:
        scene_id = prompt_info["scene_id"]

        # Gemini primary/fallback 검색어 우선, 없으면 프롬프트 기반 폴백
        queries = gemini_queries.get(scene_id, [])
        if not queries:
            queries = [_fallback_search_query(prompt_info)]

        # primary → fallback 순서로 검색 시도
        video_info = None
        for q in queries:
            if not q:
                continue
            logger.info("장면 %d: Pexels 검색 — '%s'", scene_id, q)
            video_info = _search_pexels_video(q, orientation)
            if video_info:
                break

        if not video_info:
            logger.warning("장면 %d: Pexels 영상 검색 실패 (시도: %s), 스킵", scene_id, queries)
            generated_images.append({
                "scene_id": scene_id,
                "file_path": "",
                "status": "failed",
                "media_type": "video",
            })
            continue

        video_path = output_dir / f"scene_{scene_id:03d}.mp4"
        if _download_video(video_info["url"], video_path):
            generated_images.append({
                "scene_id": scene_id,
                "file_path": str(video_path),
                "status": "success",
                "media_type": "video",
                "source": "pexels",
                "resolution": f"{video_info['width']}x{video_info['height']}",
            })
        else:
            generated_images.append({
                "scene_id": scene_id,
                "file_path": "",
                "status": "failed",
                "media_type": "video",
            })

    success_count = sum(1 for g in generated_images if g["status"] == "success")
    logger.info("Pexels 영상 다운로드 완료: %d/%d 성공", success_count, len(image_prompts))

    return {
        "step": 4,
        "source": "pexels",
        "generated_images": generated_images,
        "total_images": len(image_prompts),
        "success_count": success_count,
    }
