import glob
import math
import os
import shutil
import subprocess
import tempfile
from datetime import datetime

from flask import (
    Flask,
    after_this_request,
    jsonify,
    render_template,
    request,
    send_file,
)
from PIL import Image
from werkzeug.utils import secure_filename


app = Flask(__name__, static_folder="static", template_folder="templates")


def run_ffmpeg_extract(video_path: str, frames_dir: str, fps: float | None, width: int | None, height: int | None) -> None:
    """Extract frames from the source video into frames_dir as PNGs that retain alpha."""
    pattern = os.path.join(frames_dir, "frame_%05d.png")
    filters: list[str] = []
    if fps:
        filters.append(f"fps={fps}")
    if width or height:
        # Use -1 for dimension we want ffmpeg to preserve with aspect ratio
        w = width if width else -1
        h = height if height else -1
        filters.append(f"scale={w}:{h}:flags=lanczos")
    # Force RGBA to keep alpha if present
    filters.append("format=rgba")
    vf = ",".join(filters)

    cmd = ["ffmpeg", "-y", "-i", video_path]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-pix_fmt", "rgba", pattern]

    completed = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode(errors="ignore") or "ffmpeg failed")


def build_sprite_sheet(frames_dir: str, columns: int | None, rows: int | None, include_alpha: bool) -> Image.Image:
    """Assemble extracted frames into a single sprite sheet image."""
    frame_paths = sorted(glob.glob(os.path.join(frames_dir, "frame_*.png")))
    if not frame_paths:
        raise ValueError("No frames were extracted from the video.")

    mode = "RGBA" if include_alpha else "RGB"
    frames = [Image.open(path).convert(mode) for path in frame_paths]
    frame_width, frame_height = frames[0].size
    total = len(frames)

    if columns and columns > 0:
        cols = columns
        rows_count = math.ceil(total / columns)
    elif rows and rows > 0:
        rows_count = rows
        cols = math.ceil(total / rows)
    else:
        cols = math.ceil(math.sqrt(total))
        rows_count = math.ceil(total / cols)

    sheet_width = frame_width * cols
    sheet_height = frame_height * rows_count
    background = (0, 0, 0, 0) if include_alpha else (0, 0, 0)
    sheet = Image.new(mode, (sheet_width, sheet_height), background)

    for index, frame in enumerate(frames):
        x = (index % cols) * frame_width
        y = (index // cols) * frame_height
        sheet.paste(frame, (x, y))

    return sheet


def save_sheet(sheet: Image.Image, output_dir: str, fmt: str, include_alpha: bool, compression: int) -> str:
    """Save the sprite sheet to disk with the requested format and compression."""
    fmt = fmt.lower()
    os.makedirs(output_dir, exist_ok=True)
    filename = f"spritesheet_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{fmt}"
    out_path = os.path.join(output_dir, filename)

    if fmt == "png":
        # Pillow compress_level is 0-9 (lower is faster, higher is smaller)
        clamped = max(0, min(compression, 9))
        sheet.save(out_path, format="PNG", compress_level=clamped)
    elif fmt in {"jpg", "jpeg"}:
        # JPEG has no alpha; ensure mode is RGB and use quality (1-95)
        if sheet.mode != "RGB":
            sheet = sheet.convert("RGB")
        quality = max(1, min(compression, 95))
        sheet.save(out_path, format="JPEG", quality=quality, optimize=True, progressive=True)
    else:
        raise ValueError("Unsupported output format.")

    return out_path


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/convert", methods=["POST"])
def convert():
    video = request.files.get("video")
    if not video:
        return jsonify({"error": "No video file uploaded."}), 400

    work_dir = tempfile.mkdtemp(prefix="mov2sheet_")
    video_path = os.path.join(work_dir, secure_filename(video.filename) or "input.mov")
    video.save(video_path)
    frames_dir = os.path.join(work_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    try:
        fps_val = request.form.get("fps")
        fps = float(fps_val) if fps_val else None
        width = int(request.form.get("frame_width")) if request.form.get("frame_width") else None
        height = int(request.form.get("frame_height")) if request.form.get("frame_height") else None
        columns = int(request.form.get("columns")) if request.form.get("columns") else None
        rows = int(request.form.get("rows")) if request.form.get("rows") else None
        include_alpha = request.form.get("alpha") == "on"
        output_format = (request.form.get("format") or "png").lower()
        compression = int(request.form.get("compression") or 6)

        if output_format in {"jpg", "jpeg"}:
            include_alpha = False  # JPEG cannot keep alpha

        run_ffmpeg_extract(video_path, frames_dir, fps, width, height)
        sheet = build_sprite_sheet(frames_dir, columns, rows, include_alpha)
        output_path = save_sheet(sheet, work_dir, output_format, include_alpha, compression)

    except Exception as exc:  # pylint: disable=broad-except
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({"error": str(exc)}), 400

    @after_this_request
    def cleanup(response):  # type: ignore[override]
        shutil.rmtree(work_dir, ignore_errors=True)
        return response

    # Build metadata headers so the frontend can preview the sprite animation
    frame_paths = sorted(glob.glob(os.path.join(frames_dir, "frame_*.png")))
    total_frames = len(frame_paths)
    with Image.open(frame_paths[0]) as first_frame:
        frame_width, frame_height = first_frame.size
    if columns and columns > 0:
        cols = columns
        rows_used = math.ceil(total_frames / cols)
    elif rows and rows > 0:
        rows_used = rows
        cols = math.ceil(total_frames / rows_used)
    else:
        cols = math.ceil(math.sqrt(total_frames))
        rows_used = math.ceil(total_frames / cols)

    mimetype = "image/png" if output_format == "png" else "image/jpeg"
    response = send_file(
        output_path,
        mimetype=mimetype,
        as_attachment=True,
        download_name=os.path.basename(output_path),
    )
    response.headers["X-Frames"] = str(total_frames)
    response.headers["X-Cols"] = str(cols)
    response.headers["X-Rows"] = str(rows_used)
    response.headers["X-Frame-Width"] = str(frame_width)
    response.headers["X-Frame-Height"] = str(frame_height)
    return response


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
