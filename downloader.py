"""
Telegram Channel Downloader
Downloads videos, PDFs, and text descriptions from a Telegram channel
using the Telethon library.
"""

import os
import re
import json
import asyncio
import logging
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote
from typing import Optional, Callable

from telethon import TelegramClient
from telethon.tl.types import (
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    MessageMediaDocument,
    MessageMediaPhoto,
)
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest

logger = logging.getLogger(__name__)


class SyncProgress:
    """Tracks the progress of a channel sync operation."""

    def __init__(self):
        self.total_messages = 0
        self.processed_messages = 0
        self.downloaded_videos = 0
        self.downloaded_pdfs = 0
        self.current_file = ""
        self.is_syncing = False
        self.error: Optional[str] = None
        self.channel_name = ""

    @property
    def percentage(self) -> float:
        if self.total_messages == 0:
            return 0
        return round((self.processed_messages / self.total_messages) * 100, 1)

    def to_dict(self) -> dict:
        return {
            "total_messages": self.total_messages,
            "processed_messages": self.processed_messages,
            "downloaded_videos": self.downloaded_videos,
            "downloaded_pdfs": self.downloaded_pdfs,
            "current_file": self.current_file,
            "is_syncing": self.is_syncing,
            "percentage": self.percentage,
            "error": self.error,
            "channel_name": self.channel_name,
        }


class TelegramDownloader:
    """Downloads content from Telegram channels."""

    def __init__(self, api_id: int, api_hash: str, session_name: str = "telegram_session"):
        self.api_id = api_id
        self.api_hash = api_hash
        self.session_name = session_name
        self.client: Optional[TelegramClient] = None
        self.progress = SyncProgress()
        self.base_download_dir = Path("downloads")

    async def connect(self):
        """Connect to Telegram. First run will require phone number + OTP."""
        if self.client and self.client.is_connected():
            logger.info("Already connected to Telegram")
            return
        if self.client is None:
            self.client = TelegramClient(self.session_name, self.api_id, self.api_hash)
        await self.client.start()
        logger.info("Connected to Telegram successfully")

    async def disconnect(self):
        """Disconnect from Telegram."""
        if self.client:
            await self.client.disconnect()

    def _sanitize_filename(self, name: str) -> str:
        """Remove invalid characters from filenames."""
        # Remove or replace invalid characters
        sanitized = re.sub(r'[<>:"/\\|?*]', '_', name)
        # Collapse multiple underscores
        sanitized = re.sub(r'_+', '_', sanitized)
        # Trim length
        return sanitized[:200].strip('_. ')

    def _extract_title(self, text: str) -> str:
        """Extract a title from message text."""
        if not text:
            return "Untitled"
        # Take first line as title, strip markdown/formatting
        first_line = text.strip().split('\n')[0]
        # Remove markdown bold/italic markers
        first_line = re.sub(r'[*_`#]', '', first_line)
        # Trim to reasonable length
        title = first_line[:120].strip()
        return title if title else "Untitled"

    def _get_file_extension(self, document) -> str:
        """Get file extension from a document."""
        for attr in document.attributes:
            if isinstance(attr, DocumentAttributeFilename):
                _, ext = os.path.splitext(attr.file_name)
                return ext.lower()
        return ""

    def _get_original_filename(self, document) -> Optional[str]:
        """Get original filename from a document."""
        for attr in document.attributes:
            if isinstance(attr, DocumentAttributeFilename):
                return attr.file_name
        return None

    def _is_video(self, document) -> bool:
        """Check if a document is a video."""
        for attr in document.attributes:
            if isinstance(attr, DocumentAttributeVideo):
                return True
        mime = getattr(document, 'mime_type', '') or ''
        return mime.startswith('video/')

    def _is_pdf(self, document) -> bool:
        """Check if a document is a PDF."""
        mime = getattr(document, 'mime_type', '') or ''
        if mime == 'application/pdf':
            return True
        ext = self._get_file_extension(document)
        return ext == '.pdf'

    def _is_document_file(self, document) -> bool:
        """Check if a document is a downloadable document (PDF, PPT, etc)."""
        mime = getattr(document, 'mime_type', '') or ''
        doc_mimes = [
            'application/pdf',
            'application/vnd.ms-powerpoint',
            'application/vnd.openxmlformats-officedocument.presentationml.presentation',
            'application/msword',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        ]
        if mime in doc_mimes:
            return True
        ext = self._get_file_extension(document)
        return ext in ['.pdf', '.ppt', '.pptx', '.doc', '.docx']

    async def sync_channel(self, channel_link: str, limit: Optional[int] = None):
        """
        Sync all content from a Telegram channel.
        
        Args:
            channel_link: The channel username or invite link (e.g., 'channelname' or 'https://t.me/channelname')
            limit: Maximum number of messages to fetch. None = all messages.
        """
        if not self.client:
            await self.connect()

        self.progress = SyncProgress()
        self.progress.is_syncing = True

        try:
            # Resolve the channel entity
            channel_input = channel_link.strip()
            # URL-decode (handles %20 -> space, etc.)
            channel_input = unquote(channel_input)
            # Handle various link formats
            channel_input = channel_input.replace('https://t.me/', '')
            channel_input = channel_input.replace('http://t.me/', '')
            channel_input = channel_input.replace('t.me/', '')
            channel_input = channel_input.strip('/')

            # Check if it's a private invite link (starts with +, space, or joinchat/)
            # Note: %20 in URLs decodes to space, but in Telegram invite links it represents +
            invite_hash = None
            if channel_input.startswith('+'):
                invite_hash = channel_input[1:]
            elif channel_input.startswith(' '):
                # %20 decoded to space — this is actually a + invite link
                invite_hash = channel_input.lstrip(' ')
            elif channel_input.startswith('joinchat/'):
                invite_hash = channel_input.replace('joinchat/', '')

            if invite_hash:
                logger.info(f"Resolving private invite link with hash: {invite_hash}")
                entity = None
                try:
                    # First try to check the invite
                    result = await self.client(CheckChatInviteRequest(invite_hash))
                    logger.info(f"CheckChatInvite result type: {type(result).__name__}")
                    # ChatInviteAlready means we're already a member
                    if hasattr(result, 'chat') and result.chat:
                        entity = result.chat
                        logger.info(f"Already a member of: {getattr(entity, 'title', 'unknown')}")
                    elif hasattr(result, 'title'):
                        # ChatInvite — not joined yet, need to import
                        logger.info(f"Joining channel: {result.title}")
                        updates = await self.client(ImportChatInviteRequest(invite_hash))
                        entity = updates.chats[0]
                except Exception as e:
                    logger.info(f"Invite check failed ({e}), trying alternative methods...")

                if entity is None:
                    # Try using the full t.me/+hash link format
                    try:
                        full_link = f"https://t.me/+{invite_hash}"
                        logger.info(f"Trying get_entity with: {full_link}")
                        entity = await self.client.get_entity(full_link)
                    except Exception as e2:
                        logger.info(f"Full link failed ({e2}), trying import...")
                        # Last resort: try to join via import
                        try:
                            updates = await self.client(ImportChatInviteRequest(invite_hash))
                            entity = updates.chats[0]
                        except Exception as e3:
                            raise ValueError(
                                f"Could not resolve invite link. Make sure you are a member of the channel. Error: {e3}"
                            )
            else:
                logger.info(f"Resolving public channel: {channel_input}")
                entity = await self.client.get_entity(channel_input)
            channel_name = self._sanitize_filename(getattr(entity, 'title', channel_input))
            self.progress.channel_name = channel_name

            # Create download directories
            channel_dir = self.base_download_dir / channel_name
            videos_dir = channel_dir / "videos"
            docs_dir = channel_dir / "docs"
            thumbs_dir = channel_dir / "thumbs"
            videos_dir.mkdir(parents=True, exist_ok=True)
            docs_dir.mkdir(parents=True, exist_ok=True)
            thumbs_dir.mkdir(parents=True, exist_ok=True)

            # First pass: count messages
            logger.info("Counting messages...")
            self.progress.current_file = "Counting messages..."
            message_count = 0
            async for _ in self.client.iter_messages(entity, limit=limit):
                message_count += 1
            self.progress.total_messages = message_count
            logger.info(f"Found {message_count} messages")

            # Second pass: download content
            lectures = []
            async for message in self.client.iter_messages(entity, limit=limit, reverse=True):
                self.progress.processed_messages += 1

                if not message.media and not message.text:
                    continue

                lecture_entry = {
                    "id": str(message.id),
                    "title": "",
                    "description": message.text or "",
                    "video_path": None,
                    "pdf_path": None,
                    "doc_paths": [],
                    "thumbnail": None,
                    "date": message.date.isoformat() if message.date else "",
                    "views": getattr(message, 'views', 0) or 0,
                }

                lecture_entry["title"] = self._extract_title(message.text)

                has_media = False

                if isinstance(message.media, MessageMediaDocument) and message.media.document:
                    doc = message.media.document

                    if self._is_video(doc):
                        # Download video
                        original_name = self._get_original_filename(doc)
                        if original_name:
                            video_filename = self._sanitize_filename(original_name)
                        else:
                            video_filename = f"lecture_{message.id}.mp4"

                        video_path = videos_dir / video_filename
                        if not video_path.exists():
                            self.progress.current_file = f"Downloading video: {video_filename}"
                            logger.info(f"Downloading video: {video_filename}")

                            await self.client.download_media(
                                message,
                                file=str(video_path),
                            )
                            self.progress.downloaded_videos += 1
                        
                        lecture_entry["video_path"] = f"videos/{video_filename}"

                        # Try to download thumbnail
                        if hasattr(doc, 'thumbs') and doc.thumbs:
                            thumb_filename = f"thumb_{message.id}.jpg"
                            thumb_path = thumbs_dir / thumb_filename
                            if not thumb_path.exists():
                                try:
                                    await self.client.download_media(
                                        message,
                                        file=str(thumb_path),
                                        thumb=-1,  # Largest available thumbnail
                                    )
                                    lecture_entry["thumbnail"] = f"thumbs/{thumb_filename}"
                                except Exception:
                                    pass
                            else:
                                lecture_entry["thumbnail"] = f"thumbs/{thumb_filename}"

                        has_media = True

                    elif self._is_document_file(doc):
                        # Download PDF/document
                        original_name = self._get_original_filename(doc)
                        if original_name:
                            doc_filename = self._sanitize_filename(original_name)
                        else:
                            ext = self._get_file_extension(doc) or '.pdf'
                            doc_filename = f"document_{message.id}{ext}"

                        doc_path = docs_dir / doc_filename
                        if not doc_path.exists():
                            self.progress.current_file = f"Downloading: {doc_filename}"
                            logger.info(f"Downloading document: {doc_filename}")

                            await self.client.download_media(
                                message,
                                file=str(doc_path),
                            )
                            self.progress.downloaded_pdfs += 1

                        relative_path = f"docs/{doc_filename}"
                        if self._is_pdf(doc):
                            lecture_entry["pdf_path"] = relative_path
                        lecture_entry["doc_paths"].append({
                            "name": original_name or doc_filename,
                            "path": relative_path,
                        })
                        has_media = True

                # Only add entries that have media or substantial text
                if has_media or (message.text and len(message.text.strip()) > 20):
                    lectures.append(lecture_entry)

            # Post-process: try to merge related entries
            # (e.g., a text message right before/after a video message about the same topic)
            merged_lectures = self._merge_related_entries(lectures)

            # Save manifest
            manifest_path = channel_dir / "lectures.json"
            manifest_data = {
                "channel_name": channel_name,
                "channel_link": channel_link,
                "synced_at": datetime.now().isoformat(),
                "total_lectures": len(merged_lectures),
                "lectures": merged_lectures,
            }
            with open(manifest_path, 'w', encoding='utf-8') as f:
                json.dump(manifest_data, f, indent=2, ensure_ascii=False)

            self.progress.current_file = "Sync complete!"
            logger.info(f"Sync complete. {len(merged_lectures)} lectures saved.")
            return manifest_data

        except Exception as e:
            self.progress.error = str(e)
            logger.error(f"Sync error: {e}", exc_info=True)
            raise
        finally:
            self.progress.is_syncing = False

    def _merge_related_entries(self, entries: list) -> list:
        """
        Merge consecutive entries where one has media and the adjacent one has description.
        This handles the common Telegram pattern where description is posted as a
        separate message right before or after the media.
        """
        if len(entries) < 2:
            return entries

        merged = []
        skip_next = False

        for i, entry in enumerate(entries):
            if skip_next:
                skip_next = False
                continue

            if i + 1 < len(entries):
                next_entry = entries[i + 1]

                # Current has video but no description, next has description but no video
                if (entry["video_path"] and not entry["description"].strip()
                        and not next_entry["video_path"] and next_entry["description"].strip()):
                    entry["description"] = next_entry["description"]
                    entry["title"] = self._extract_title(next_entry["description"])
                    # Also grab any docs from next
                    if next_entry["pdf_path"]:
                        entry["pdf_path"] = next_entry["pdf_path"]
                    entry["doc_paths"].extend(next_entry["doc_paths"])
                    skip_next = True

                # Current has description but no video, next has video but no description
                elif (not entry["video_path"] and entry["description"].strip()
                      and next_entry["video_path"] and not next_entry["description"].strip()):
                    next_entry["description"] = entry["description"]
                    next_entry["title"] = self._extract_title(entry["description"])
                    # Also keep docs from current
                    if entry["pdf_path"] and not next_entry["pdf_path"]:
                        next_entry["pdf_path"] = entry["pdf_path"]
                    next_entry["doc_paths"] = entry["doc_paths"] + next_entry["doc_paths"]
                    # Don't add current, let next be added
                    continue

            merged.append(entry)

        return merged

    async def get_channels(self) -> list:
        """Get list of already downloaded channels."""
        channels = []
        if self.base_download_dir.exists():
            for channel_dir in self.base_download_dir.iterdir():
                if channel_dir.is_dir():
                    manifest = channel_dir / "lectures.json"
                    if manifest.exists():
                        with open(manifest, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                        channels.append({
                            "name": data.get("channel_name", channel_dir.name),
                            "link": data.get("channel_link", ""),
                            "total_lectures": data.get("total_lectures", 0),
                            "synced_at": data.get("synced_at", ""),
                        })
        return channels
