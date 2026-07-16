"""
FastAPI server for the Telegram Lecture Viewer web interface.
Provides API endpoints for syncing channels, listing lectures,
and serving downloaded media files.
"""

import os
import json
import asyncio
import logging
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

from downloader import TelegramDownloader

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="Telegram Lecture Viewer", version="1.0.0")

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize downloader
API_ID = os.getenv("TELEGRAM_API_ID")
API_HASH = os.getenv("TELEGRAM_API_HASH")

if not API_ID or not API_HASH:
    logger.warning(
        "TELEGRAM_API_ID and TELEGRAM_API_HASH not set! "
        "Copy .env.example to .env and fill in your credentials from https://my.telegram.org/apps"
    )

downloader: Optional[TelegramDownloader] = None


def get_downloader() -> TelegramDownloader:
    """Get or create the downloader singleton."""
    global downloader
    if downloader is None:
        if not API_ID or not API_HASH:
            raise HTTPException(
                status_code=500,
                detail="Telegram API credentials not configured. Set TELEGRAM_API_ID and TELEGRAM_API_HASH in .env file."
            )
        downloader = TelegramDownloader(int(API_ID), API_HASH)
    return downloader


# --- Request/Response Models ---

class SyncRequest(BaseModel):
    channel_link: str
    limit: Optional[int] = None


class SyncResponse(BaseModel):
    message: str
    channel_name: str = ""


# --- API Endpoints ---

@app.post("/api/sync")
async def sync_channel(request: SyncRequest):
    """Start syncing a Telegram channel. Runs in background."""
    dl = get_downloader()

    if dl.progress.is_syncing:
        raise HTTPException(status_code=409, detail="A sync is already in progress")

    async def run_sync():
        try:
            await dl.connect()
            await dl.sync_channel(request.channel_link, limit=request.limit)
        except Exception as e:
            logger.error(f"Sync failed: {e}", exc_info=True)
            dl.progress.error = str(e)
            dl.progress.is_syncing = False

    # Start sync in background
    asyncio.create_task(run_sync())

    return {"message": "Sync started", "status": "syncing"}


@app.get("/api/status")
async def get_status():
    """Get current sync progress."""
    if downloader is None:
        return {
            "total_messages": 0,
            "processed_messages": 0,
            "downloaded_videos": 0,
            "downloaded_pdfs": 0,
            "current_file": "",
            "is_syncing": False,
            "percentage": 0,
            "error": None,
            "channel_name": "",
        }
    return downloader.progress.to_dict()


@app.get("/api/channels")
async def list_channels():
    """List all downloaded channels."""
    dl = get_downloader()
    channels = await dl.get_channels()
    return {"channels": channels}


@app.get("/api/lectures")
async def list_lectures(channel: Optional[str] = None):
    """List all lectures, optionally filtered by channel name."""
    downloads_dir = Path("downloads")
    if not downloads_dir.exists():
        return {"lectures": [], "channel_name": ""}

    all_lectures = []
    channel_name = ""

    for channel_dir in downloads_dir.iterdir():
        if not channel_dir.is_dir():
            continue

        # Filter by channel name if specified
        if channel and channel_dir.name != channel:
            continue

        manifest = channel_dir / "lectures.json"
        if not manifest.exists():
            continue

        with open(manifest, 'r', encoding='utf-8') as f:
            data = json.load(f)

        channel_name = data.get("channel_name", channel_dir.name)

        for lecture in data.get("lectures", []):
            # Add channel prefix to paths
            if lecture.get("video_path"):
                lecture["video_url"] = f"/media/{channel_dir.name}/{lecture['video_path']}"
            if lecture.get("pdf_path"):
                lecture["pdf_url"] = f"/media/{channel_dir.name}/{lecture['pdf_path']}"
            if lecture.get("thumbnail"):
                lecture["thumbnail_url"] = f"/media/{channel_dir.name}/{lecture['thumbnail']}"
            for doc in lecture.get("doc_paths", []):
                doc["url"] = f"/media/{channel_dir.name}/{doc['path']}"
            lecture["channel"] = channel_name
            all_lectures.append(lecture)

    return {
        "lectures": all_lectures,
        "channel_name": channel_name,
        "total": len(all_lectures),
    }


@app.get("/api/lectures/{lecture_id}")
async def get_lecture(lecture_id: str, channel: Optional[str] = None):
    """Get a single lecture by ID."""
    result = await list_lectures(channel)
    for lecture in result["lectures"]:
        if lecture["id"] == lecture_id:
            return lecture
    raise HTTPException(status_code=404, detail="Lecture not found")


# --- Media Serving with Range Support ---

@app.get("/media/{path:path}")
async def serve_media(path: str, request: Request):
    """Serve media files with range request support for video seeking."""
    file_path = Path("downloads") / path

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    file_size = file_path.stat().st_size

    # Determine content type
    ext = file_path.suffix.lower()
    content_types = {
        '.mp4': 'video/mp4',
        '.mkv': 'video/x-matroska',
        '.avi': 'video/x-msvideo',
        '.webm': 'video/webm',
        '.pdf': 'application/pdf',
        '.jpg': 'image/jpeg',
        '.jpeg': 'image/jpeg',
        '.png': 'image/png',
        '.doc': 'application/msword',
        '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        '.ppt': 'application/vnd.ms-powerpoint',
        '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    }
    content_type = content_types.get(ext, 'application/octet-stream')

    # Handle range requests (for video seeking)
    range_header = request.headers.get("range")

    if range_header:
        # Parse range header: bytes=start-end
        range_match = range_header.replace("bytes=", "").split("-")
        start = int(range_match[0]) if range_match[0] else 0
        end = int(range_match[1]) if range_match[1] else file_size - 1

        if start >= file_size:
            raise HTTPException(status_code=416, detail="Range not satisfiable")

        end = min(end, file_size - 1)
        content_length = end - start + 1

        def iter_file():
            with open(file_path, 'rb') as f:
                f.seek(start)
                remaining = content_length
                while remaining > 0:
                    chunk_size = min(8192, remaining)
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        return StreamingResponse(
            iter_file(),
            status_code=206,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(content_length),
                "Content-Type": content_type,
            },
        )
    else:
        return FileResponse(
            str(file_path),
            media_type=content_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(file_size),
            },
        )


# --- Serve Frontend ---

# Mount static assets (CSS, JS)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def serve_frontend():
    """Serve the main frontend page."""
    return FileResponse("static/index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)
