import json
import re
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from flask import Flask, jsonify, render_template, request, send_file
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16_384
choices = URLSafeTimedSerializer(secrets.token_bytes(32))
MP3_BITRATES = (128, 192, 320)


def youtube_url(value):
    parts = urlsplit(value.strip())
    if parts.scheme not in {"https", "http"} or parts.username is not None:
        raise ValueError("Enter a YouTube video link.")
    host = parts.hostname
    path = parts.path.strip("/").split("/")
    video_id = ""
    if host == "youtu.be" and len(path) == 1:
        video_id = path[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if path == ["watch"]:
            video_id = parse_qs(parts.query).get("v", [""])[0]
        elif len(path) == 2 and path[0] in {"shorts", "live", "embed"}:
            video_id = path[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("Enter a link to a single YouTube video.")
    return f"https://www.youtube.com/watch?v={video_id}"


def yt_dlp(url, *options, timeout):
    return subprocess.run(
        [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
         "--js-runtimes", "node", "--socket-timeout", "15", *options, "--", url],
        check=True, capture_output=True, text=True, timeout=timeout,
    ).stdout


def available_video_formats(formats):
    audio_only = any(
        item.get("vcodec") == "none" and item.get("acodec") not in {None, "none"}
        for item in formats
    )
    for item in reversed(formats):
        format_id = item.get("format_id", "")
        if not (item.get("height") and item.get("vcodec") not in {None, "none"}
                and re.fullmatch(r"[A-Za-z0-9_.-]+", format_id)):
            continue
        has_audio = item.get("acodec") not in {None, "none"}
        if not has_audio and not audio_only:
            continue
        selector = format_id if has_audio else f"{format_id}+bestaudio"
        resolution = item.get("resolution") or f"{item['height']}p"
        fps = f" · {item['fps']:g} fps" if item.get("fps") else ""
        codec = item["vcodec"]
        label = f"{resolution}{fps} · {codec} · source {format_id}"
        yield label, selector, item["height"]


def media_error(error, action):
    detail = (getattr(error, "stderr", None) or "").lower()
    if action == "encode":
        return jsonify(error="Could not convert this stream to the selected file type."), 502
    if isinstance(error, subprocess.TimeoutExpired):
        return jsonify(error="This request took too long. Try again or select a smaller format."), 504
    if any(word in detail for word in ("proxy", "tunnel", "connection", "network", "403")):
        return jsonify(error="Could not reach the video. Check network access to YouTube and its media servers."), 502
    if "sign in" in detail or "confirm you" in detail:
        return jsonify(error="YouTube requires sign-in or verification for this request."), 502
    return jsonify(error="YouTube did not return this video or format. It may be unavailable or restricted."), 502


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/formats")
def formats():
    url_input = request.form.get("url", "")
    try:
        url = youtube_url(url_input)
    except ValueError as error:
        return jsonify(error=str(error)), 400

    try:
        info = json.loads(yt_dlp(url, "--dump-single-json", "--skip-download", timeout=45))
    except (subprocess.SubprocessError, json.JSONDecodeError) as error:
        return media_error(error, "lookup")

    if info.get("is_live") or info.get("live_status") in {"is_upcoming", "post_live"}:
        return jsonify(error="Try again once the livestream recording is available."), 400

    title = info.get("title") or "YouTube video"
    source_formats = [item for item in info.get("formats", []) if not item.get("has_drm")]
    options = []

    def add_option(kind, label, selector, bitrate=None, height=None):
        options.append({
            "kind": kind, "label": label, "height": height, "bitrate": bitrate,
            "token": choices.dumps([url, title, kind, selector, bitrate]),
        })

    for label, selector, height in available_video_formats(source_formats):
        add_option("mp4", label, selector, height=height)
    if any(item.get("acodec") not in {None, "none"} for item in source_formats):
        for bitrate in MP3_BITRATES:
            add_option("mp3", f"{bitrate} kbps", "bestaudio/best", bitrate=bitrate)
    if not options:
        return jsonify(error="No downloadable audio or video formats were found."), 404
    return jsonify(title=title, options=options)


@app.post("/api/download")
def download():
    try:
        url, title, kind, selector, bitrate = choices.loads(
            request.form.get("choice", ""), max_age=1800,
        )
    except BadSignature:
        return jsonify(error="This selection expired or is invalid. Check the link again."), 400

    temp = TemporaryDirectory(prefix="youtube-downloader-")
    workdir = Path(temp.name)
    try:
        try:
            result = yt_dlp(
                url, "--no-simulate", "--no-progress", "-f", selector, "--merge-output-format", "mkv",
                "-o", str(workdir / "source.%(ext)s"), "--print", "after_move:filepath",
                timeout=300,
            )
        except subprocess.SubprocessError as error:
            return media_error(error, "download")

        output = workdir / f"download.{kind}"
        source = Path(result.strip())
        if source.parent != workdir or not source.is_file():
            return jsonify(error="The selected stream did not produce a media file."), 502
        if kind == "mp3":
            codecs = ["-vn", "-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
        else:
            codecs = ["-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264",
                      "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                      "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-movflags", "+faststart"]
        try:
            subprocess.run(
                ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(source),
                 *codecs, str(output)], check=True, capture_output=True, timeout=300,
            )
        except (OSError, subprocess.SubprocessError) as error:
            return media_error(error, "encode")
        response = send_file(
            output, as_attachment=True, download_name=f"{secure_filename(title)[:120] or 'video'}.{kind}",
            conditional=False, max_age=0,
        )
        response.direct_passthrough = False
        response.call_on_close(temp.cleanup)
        return response
    finally:
        if "response" not in locals():
            temp.cleanup()
