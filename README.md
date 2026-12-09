# ClipKeep

Paste a YouTube video link and check its available formats. Select a video source to save as an MP4 with audio, or select an MP3 bitrate to save audio only. The app prefers 720p when available and includes the other downloadable video sources in the picker.

## Run locally

Install Python 3.12, FFmpeg with the H.264, AAC, and MP3 encoders, and Node.js 22 or newer. Then run these commands from the checkout.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/waitress-serve --listen=127.0.0.1:3000 app:app
```

Open http://127.0.0.1:3000. The app needs outbound HTTPS access to YouTube and its media servers. YouTube can limit available streams or require verification. Use videos you have permission to download. The server deletes temporary media after sending the response. The browser receives the complete file before starting its save, so very large downloads can use substantial browser memory.
