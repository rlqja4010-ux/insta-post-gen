import os
import io
import json
import base64
import textwrap
import urllib.request
import shutil
from flask import Flask, render_template, request, jsonify
from PIL import Image, ImageDraw, ImageFont
import anthropic

app = Flask(__name__)

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
# Vercel 서버리스는 /tmp만 쓰기 가능
_local_font_dir = os.path.join(os.path.dirname(__file__), "fonts")
FONT_DIR = _local_font_dir if os.access(os.path.dirname(_local_font_dir), os.W_OK) else "/tmp/fonts"
os.makedirs(FONT_DIR, exist_ok=True)

FONTS = {
    "handwriting": {
        "url": "https://fonts.gstatic.com/s/nanumpenscript/v25/daaDSSYiLGqEal3MvdA_FOL_3FkN2z4.ttf",
        "path": os.path.join(FONT_DIR, "NanumPen.ttf"),
        "fallback": "C:/Windows/Fonts/malgun.ttf",
    },
    "gothic": {
        "url": "https://fonts.gstatic.com/s/nanumgothic/v23/PN_3Rfi-oW3hYwmKDpxS7F_LQv37zg.ttf",
        "path": os.path.join(FONT_DIR, "NanumGothic.ttf"),
        "fallback": "C:/Windows/Fonts/malgunbd.ttf",
    },
}

def ensure_fonts():
    for name, info in FONTS.items():
        if not os.path.exists(info["path"]):
            try:
                urllib.request.urlretrieve(info["url"], info["path"])
            except Exception:
                fallback = info.get("fallback", "")
                if fallback and os.path.exists(fallback):
                    shutil.copy(fallback, info["path"])

ensure_fonts()

def get_font_path(font_type):
    info = FONTS[font_type]
    if os.path.exists(info["path"]):
        return info["path"]
    fallback = info.get("fallback", "")
    return fallback if os.path.exists(fallback) else None

def generate_quote_and_song(theme: str) -> dict:
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    prompt = f"""주제: {theme}

아래 JSON만 출력 (다른 말 없이):

{{
  "quote": "3~5줄 감성 글귀 (줄바꿈은 \\n 사용)",
  "song_title": "어울리는 한국 노래 제목",
  "song_artist": "가수명",
  "song_reason": "이 노래를 고른 이유 한 줄"
}}

조건: 글귀는 담백하고 여운 있게. 실제 존재하는 노래."""

    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}]
    )
    text = msg.content[0].text.strip()
    if "```" in text:
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())

SIZE = (1080, 1080)
MAX_THEME = 100
REQUIRED_KEYS = ("quote", "song_title", "song_artist", "song_reason")

def make_image_b64(quote, song_title, song_artist, font_type) -> str:
    img = Image.new("RGB", SIZE, (10, 10, 10))
    draw = ImageDraw.Draw(img)

    font_path = get_font_path(font_type)

    def load(size):
        try:
            return ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
        except Exception:
            return ImageFont.load_default()

    font_song, font_artist = load(30), load(26)

    # 글이 길면 글자 크기를 줄여 이미지 안에 들어오게 한다(AI가 긴 글을 줄 때 아래가 잘리던 것)
    MAX_BLOCK = SIZE[1] - 360   # 글귀 영역 최대 높이(아래 노래 정보 자리 확보)
    for size in range(52, 27, -4):
        font_main = load(size)
        width = max(10, int(18 * 52 / size))
        lines = []
        for line in quote.split("\n"):
            lines.extend(textwrap.wrap(line, width=width) if line else [""])
        line_height = int(size * 72 / 52)
        total_h = len(lines) * line_height
        if total_h <= MAX_BLOCK:
            break
    # 가장 작은 글자로도 안 들어가면 넘치는 줄은 줄이고 끝에 말줄임표
    max_lines = max(1, MAX_BLOCK // line_height)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip()[:max(0, width - 1)] + "…"
        total_h = len(lines) * line_height
    y_start = max(40, (SIZE[1] - total_h) // 2 - 60)

    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font_main)
        w = bbox[2] - bbox[0]
        x = (SIZE[0] - w) // 2
        draw.text((x, y_start + i * line_height), line, font=font_main, fill=(240, 235, 228))

    line_y = y_start + len(lines) * line_height + 44
    draw.line([(160, line_y), (920, line_y)], fill=(130, 120, 110), width=1)

    song_text = f"\u266a  {song_title}"
    bbox = draw.textbbox((0, 0), song_text, font=font_song)
    draw.text(((SIZE[0] - (bbox[2]-bbox[0])) // 2, line_y + 22), song_text, font=font_song, fill=(160, 140, 120))

    bbox = draw.textbbox((0, 0), song_artist, font=font_artist)
    draw.text(((SIZE[0] - (bbox[2]-bbox[0])) // 2, line_y + 62), song_artist, font=font_artist, fill=(100, 95, 90))

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()

@app.after_request
def bypass_tunnel(response):
    response.headers["Bypass-Tunnel-Reminder"] = "true"
    return response

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/generate", methods=["POST"])
def generate():
    body = request.get_json(silent=True)
    theme = body.get("theme", "") if isinstance(body, dict) else ""
    theme = theme.strip() if isinstance(theme, str) else ""
    if not theme:
        return jsonify({"error": "주제를 입력해주세요"}), 400
    if len(theme) > MAX_THEME:
        return jsonify({"error": f"주제는 {MAX_THEME}자 이하로 입력해주세요"}), 400

    try:
        data = generate_quote_and_song(theme)
        # AI 응답에 항목이 빠지거나 글자가 아니면 여기서 걸러 500 HTML 대신 안내 문구로
        for k in REQUIRED_KEYS:
            if not isinstance(data.get(k), str) or not data[k].strip():
                raise ValueError("AI 응답 형식이 달랐어요")
    except Exception as e:
        # 오류 원문(주소·키가 섞일 수 있음)은 화면에 내지 않고 종류만 안내
        app.logger.warning("generate failed: %s", type(e).__name__)
        return jsonify({"error": "글귀를 만들지 못했어요. 잠시 뒤 다시 시도해 주세요."}), 502

    hand_b64 = make_image_b64(data["quote"], data["song_title"], data["song_artist"], "handwriting")
    goth_b64 = make_image_b64(data["quote"], data["song_title"], data["song_artist"], "gothic")

    return jsonify({
        "quote": data["quote"],
        "song_title": data["song_title"],
        "song_artist": data["song_artist"],
        "song_reason": data["song_reason"],
        "hand_b64": hand_b64,
        "goth_b64": goth_b64,
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5010, debug=False)
