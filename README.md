# MOV to Sprite Sheet (local)

Small Flask app that turns a `.mov` (with or without alpha) into a game-ready sprite sheet. Uses `ffmpeg` to extract frames and Pillow to stitch them together. Tailwind UI runs locally—no uploads to third-party services.

## Quick start
1. Install dependencies: `pip install -r requirements.txt`
2. Ensure `ffmpeg` is on your PATH (run `ffmpeg -version` to confirm).
3. Start the server: `python app.py`
4. Open `http://localhost:5000` in your browser.

## Options
- Format: PNG (keeps alpha) or JPG (no alpha).
- Alpha: toggle alpha for PNG.
- FPS: leave blank to keep source FPS or set a value.
- Frame size: optional width/height to scale each frame.
- Layout: set columns **or** rows; leave both empty for auto layout.
- Compression: PNG compress level 0–9 (higher = smaller); JPG quality 1–95.

## Preview
After conversion, the UI shows a live canvas preview using the returned sprite sheet headers (frames/cols/frame size). Play/pause toggles are built in so you can verify the animation before importing.

## How it works
1. Upload MOV → saved to a temp workspace.
2. `ffmpeg` extracts frames to PNG (preserving alpha when present).
3. Pillow builds a single sprite sheet with your layout choices.
4. File downloads immediately, and temp files are cleaned up.
