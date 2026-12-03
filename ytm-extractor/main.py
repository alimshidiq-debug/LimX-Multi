import os
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from yt_dlp import YoutubeDL

app = FastAPI(title="LimX YouTube Music Extractor", version="1.0.0")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
YDL_BASE: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "skip_download": True,
    "format": "bestaudio/best",
    "js_runtimes": {"deno": {"path": os.getenv("DENO_PATH", "deno")}},
    "remote_components": ["ejs:github"],
    "extractor_args": {"youtube": {"player_client": ["web", "default"]}},
    "http_headers": {"User-Agent": UA},
}

def extract(target: str) -> dict[str, Any]:
    try:
        with YoutubeDL(dict(YDL_BASE)) as ydl:
            info = ydl.extract_info(target, download=False)
        if not info:
            raise RuntimeError("YouTube returned no track information")
        return info
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"YouTube extraction failed: {str(exc)[:300]}")

@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok", "service": "LimX YouTube Music Extractor", "version": "1.0.0"}

@app.get("/search")
def search(q: str = Query(min_length=1, max_length=200), limit: int = Query(default=15, ge=1, le=30)):
    info = extract(f"ytsearch{limit}:{q}")
    entries = info.get("entries") or []
    tracks = []
    for item in entries:
        if not item or not item.get("id") or not item.get("title"):
            continue
        tracks.append({
            "id": "ytm::" + str(item["id"]),
            "videoId": str(item["id"]),
            "title": str(item.get("title") or ""),
            "artist": str(item.get("uploader") or item.get("channel") or ""),
            "album": str(item.get("album") or ""),
            "albumCover": item.get("thumbnail"),
            "duration": int(item.get("duration") or 0),
            "audioQuality": "UNKNOWN",
            "format": "audio",
            "provider": "YouTube Music",
            "url": item.get("webpage_url") or f"https://music.youtube.com/watch?v={item['id']}",
        })
    return {"tracks": tracks, "total": len(tracks), "provider": "YouTube Music"}

@app.get("/resolve/{video_id}")
def resolve(video_id: str):
    if not video_id or len(video_id) > 32 or not all(c.isalnum() or c in "_-" for c in video_id):
        raise HTTPException(status_code=400, detail="Invalid YouTube video ID")
    info = extract(f"https://www.youtube.com/watch?v={video_id}")
    formats = [f for f in (info.get("formats") or []) if f.get("url") and f.get("acodec") != "none"]
    if not formats:
        raise HTTPException(status_code=502, detail="No playable audio format found")
    chosen = max(formats, key=lambda f: (f.get("abr") or 0, f.get("asr") or 0))
    return {
        "url": f"/audio/{video_id}",
        "provider": "YouTube Music",
        "audioQuality": "UNKNOWN",
        "mimeType": chosen.get("mime_type") or "audio/webm",
        "duration": int(info.get("duration") or 0),
        "title": info.get("title"),
    }

@app.api_route("/audio/{video_id}", methods=["GET", "HEAD"])
async def audio(video_id: str, request: Request):
    if not video_id or len(video_id) > 32 or not all(c.isalnum() or c in "_-" for c in video_id):
        raise HTTPException(status_code=400, detail="Invalid YouTube video ID")
    info = extract(f"https://www.youtube.com/watch?v={video_id}")
    formats = [f for f in (info.get("formats") or []) if f.get("url") and f.get("acodec") != "none"]
    if not formats:
        raise HTTPException(status_code=502, detail="No playable audio format found")
    chosen = max(formats, key=lambda f: (f.get("abr") or 0, f.get("asr") or 0))
    upstream_headers = {"User-Agent": UA, **(chosen.get("http_headers") or {})}
    range_header = request.headers.get("range")
    if range_header:
        upstream_headers["Range"] = range_header
    client = httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30.0, read=None))
    upstream = await client.send(
        client.build_request(request.method, chosen["url"], headers=upstream_headers),
        stream=True,
    )
    if upstream.status_code >= 400:
        await upstream.aclose()
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"Audio upstream HTTP {upstream.status_code}")
    headers = {}
    for key in ("content-type", "content-length", "content-range", "accept-ranges"):
        value = upstream.headers.get(key)
        if value:
            headers[key] = value
    headers["cache-control"] = "no-store"
    if request.method == "HEAD":
        await upstream.aclose()
        await client.aclose()
        return StreamingResponse(iter(()), status_code=upstream.status_code, headers=headers)
    async def chunks():
        try:
            async for chunk in upstream.aiter_bytes(256 * 1024):
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()
    return StreamingResponse(chunks(), status_code=upstream.status_code, headers=headers, media_type=headers.get("content-type", "application/octet-stream"))
