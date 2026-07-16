# 🎓 Telegram Lecture Viewer

A beautiful web interface to download and browse video lectures, PDFs, and notes from Telegram channels.

![Python](https://img.shields.io/badge/Python-3.8+-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.115-green) ![Telethon](https://img.shields.io/badge/Telethon-1.37-purple)

## ✨ Features

- 📥 **Download** video lectures, PDFs, and documents from any Telegram channel
- 🎬 **Video Player** with full seeking support (range requests)
- 📄 **PDF Download** and preview
- 🔍 **Search & Filter** lectures by title, description, or type
- 📊 **Real-time Progress** tracking during sync
- 🌙 **Premium Dark Theme** with glassmorphism design
- 📱 **Responsive** — works on desktop and mobile

## 🚀 Quick Start

### 1. Get Telegram API Credentials

1. Go to [my.telegram.org/apps](https://my.telegram.org/apps)
2. Log in with your phone number
3. Create a new application
4. Note your **API ID** and **API Hash**

### 2. Setup

```bash
# Navigate to project directory
cd telegram

# Create virtual environment (recommended)
python -m venv venv
venv\Scripts\activate   # Windows
# source venv/bin/activate  # Linux/Mac

# Install dependencies
pip install -r requirements.txt

# Configure credentials
copy .env.example .env
# Edit .env and fill in your TELEGRAM_API_ID and TELEGRAM_API_HASH
```

### 3. Run

```bash
python server.py
```

Open **http://localhost:8000** in your browser.

### 4. First Time Authentication

The first time you run the app and start a sync, Telethon will prompt you in the **terminal** to:
1. Enter your phone number (with country code, e.g. `+91xxxxxxxxxx`)
2. Enter the OTP code sent to your Telegram app

This only happens once — your session is saved for future runs.

## 📁 Project Structure

```
telegram/
├── server.py          # FastAPI web server
├── downloader.py      # Telegram channel downloader (Telethon)
├── requirements.txt   # Python dependencies
├── .env              # Your API credentials (create from .env.example)
├── .env.example      # Template for credentials
├── static/
│   ├── index.html    # Frontend page
│   ├── style.css     # Premium dark theme
│   └── app.js        # Frontend logic
└── downloads/        # Downloaded content (auto-created)
    └── <channel>/
        ├── videos/   # Video files
        ├── docs/     # PDFs and documents
        ├── thumbs/   # Video thumbnails
        └── lectures.json  # Metadata manifest
```

## 🔧 Configuration

| Environment Variable | Description |
|---|---|
| `TELEGRAM_API_ID` | Your Telegram API ID from my.telegram.org |
| `TELEGRAM_API_HASH` | Your Telegram API Hash from my.telegram.org |

## ⚠️ Notes

- Your Telegram account must be a **member** of the channel you want to download from
- For **private channels**, you need the invite link (e.g., `https://t.me/+xxxxx`)
- Video downloads can be **large** — ensure sufficient disk space
- Telegram has rate limits — large channels may take time to sync
