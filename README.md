# VideoMind AI

**Less Watching. More Understanding.**

VideoMind AI is a privacy-first, locally executed AI video summarization web application. Upload a video file or paste a public YouTube link (up to 10 minutes) to extract audio, transcribe speech with **OpenAI Whisper**, and generate structured, searchable summaries with **Ollama (`llama3.2:3b`)**—all optimized for an 8 GB RAM laptop with zero paid cloud APIs.

---

## Features

- **Dual Video Input Modes:** Drag-and-drop video uploads (`MP4`, `MOV`, `MKV`, `WEBM`, `AVI`) or public YouTube video links.
- **Real-Time Processing Pipeline:** Live 5-stage progress tracking backed by real Flask job polling (`validating` → `extracting_audio` → `transcribing` → `summarizing` → `finalizing`).
- **Side-by-Side Results Workspace:** Watch your video alongside a structured 6-section summary (*Video Overview*, *Detailed Summary*, *Main Topics*, *Key Concepts*, *Key Takeaways*, *Conclusion*).
- **Interactive Summary Tools:**
  - **Copy Summary** to clipboard with instant confirmation.
  - **Regenerate Summary** using the existing transcript (no re-transcription needed).
  - **Search Within Summary** with highlighted matches, match counter, Next/Previous navigation, and Clear.
  - **Download PDF** (formatted editorial PDF via ReportLab) and **Download TXT**.
- **8 GB RAM Optimized:** Enforces one heavy job at a time, unloads Whisper weights before running Ollama, chunks long transcripts, and cleans up temporary media files automatically.

---

## Technology Stack

- **Frontend:** HTML5, CSS3, Vanilla JavaScript
- **Backend:** Python, Flask
- **Speech-to-Text:** OpenAI Whisper (`base` model by default)
- **Local LLM:** Ollama (`llama3.2:3b`)
- **Media Processing:** FFmpeg / ffprobe, `yt-dlp`
- **Exports:** ReportLab (PDF), Python UTF-8 (TXT)

---

## Prerequisites & Setup (Windows PowerShell)

### 1. Python Installation
Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/). During installation, check **"Add Python to PATH"**.

Verify Python in PowerShell:
```powershell
python --version
```

### 2. Virtual Environment Setup
Navigate to the project directory (`videomind-ai`) and create a virtual environment:
```powershell
cd C:\path\to\videomind-ai
python -m venv venv
venv\Scripts\Activate.ps1
```
> If PowerShell blocks script activation, run: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`

### 3. Install Python Dependencies
```powershell
pip install -r requirements.txt
```

### 4. FFmpeg Installation & PATH Configuration
**FFmpeg must be installed separately and available on your system `PATH` (including both `ffmpeg.exe` and `ffprobe.exe`).**

Option A — Using `winget` in PowerShell:
```powershell
winget install Gyan.FFmpeg
```
Option B — Manual installation:
1. Download a Windows release build from [gyan.dev/ffmpeg/builds](https://www.gyan.dev/ffmpeg/builds/) (`ffmpeg-release-essentials.zip`).
2. Extract it to `C:\ffmpeg`.
3. Add `C:\ffmpeg\bin` to your **System Environment Variables → Path**.
4. Open a **new** PowerShell window and verify:
```powershell
ffmpeg -version
ffprobe -version
```

### 5. Ollama Installation & Llama 3.2 3B Model
1. Download and install Ollama for Windows from [ollama.com](https://ollama.com/download).
2. Pull the required Llama 3.2 3B model:
```powershell
ollama pull llama3.2:3b
```
3. Verify Ollama is running and the model is available:
```powershell
ollama list
Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags"
```
If Ollama is not running, start it from the Windows Start Menu or run `ollama serve` in a separate PowerShell window.

### 6. Whisper Setup
OpenAI Whisper is installed via `requirements.txt`. On the very first transcription run, Whisper automatically downloads the `base` model (~140 MB) to your local cache (`~/.cache/whisper`). You can configure `WHISPER_MODEL=tiny`, `base`, or `small` in `.env` (copy `.env.example` to `.env` if you wish to customize settings).

### 7. Run the Flask Application
```powershell
venv\Scripts\Activate.ps1
python app.py
```
Open your browser and visit:
**http://127.0.0.1:5000**

---

## Supported Video Formats & Limitations

- **Supported Upload Formats:** `MP4`, `MOV`, `MKV`, `WEBM`, `AVI` (where valid video and audio streams are present and readable by FFmpeg).
- **Maximum Video Duration:** **10 minutes (600 seconds)** for both uploaded files and YouTube videos.
- **Maximum Upload Size:** **250 MB** (configurable via `MAX_CONTENT_LENGTH_MB` in `.env`).
- **YouTube Support:** Supports publicly accessible YouTube videos and Shorts under 10 minutes. Private, members-only, age/login-gated, DRM-protected, or ongoing live streams are rejected.
- **Concurrency:** Only **one** heavy video-processing job runs at a time to protect 8 GB RAM systems.

---

## Running Automated Tests

```powershell
venv\Scripts\Activate.ps1
pytest tests -v
```

---

## Troubleshooting

- **"FFmpeg is not installed or not available in your system PATH"**
  Ensure `ffmpeg.exe` and `ffprobe.exe` are on your `PATH`, then open a fresh PowerShell terminal and restart `python app.py`.
- **"Ollama is not running on this machine"**
  Start the Ollama desktop app or run `ollama serve` in PowerShell, then confirm `http://127.0.0.1:11434/api/tags` responds.
- **"Ollama model 'llama3.2:3b' is not installed locally"**
  Run `ollama pull llama3.2:3b` in PowerShell.
- **"No clear spoken content was detected"**
  Ensure the video contains an audible speech track (music-only or silent videos cannot be summarized).
- **Slow processing on CPU**
  Keep `WHISPER_MODEL=base` (or switch to `tiny` in `.env` for faster transcription on low-memory CPUs) and close heavy background apps while summarizing.
