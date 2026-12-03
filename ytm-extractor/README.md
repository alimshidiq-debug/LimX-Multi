# LimX YouTube Music Extractor

Railway service used by LimX-Multi as the fourth provider (Fallback 3).

## Deploy on Railway

Create a Railway project from this GitHub repository and set the service root directory to the repository root. The included railway.json builds `ytm-extractor/Dockerfile`. Generate a public domain after the first successful deployment.

## API

- `GET /health`
- `GET /search?q=track&limit=15`
- `GET /resolve/{video_id}`
- `GET /audio/{video_id}` (supports HTTP Range for seeking)

The audio endpoint proxies the media stream so the BitChord client does not depend on a short-lived YouTube URL.

This service extracts publicly playable YouTube audio. It does not bypass sign-in, paid access, DRM, or regional restrictions. Availability and playback remain subject to YouTube and upstream extractor changes.
