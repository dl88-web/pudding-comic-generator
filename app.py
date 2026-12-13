#!/usr/bin/env python3
"""
布丁漫畫生成器 API — Pudding Comic Generator API
連到布丁：這個 API 就是布丁在背後用的同一套漫畫邏輯。
- 在 Muse 聊天裡跟布丁說「幫我畫漫畫…」，布丁就用這裡的角色設定 + 分鏡邏輯來做。
- 外部程式也可以直接呼叫這個 API，拿到分鏡、對白、圖片提示詞，再請布丁生成圖片。

只用 Python 標準函式庫，不用裝 FastAPI / Flask，直接就能跑。
啟動：python3 app.py
預設：http://127.0.0.1:8765

Endpoints:
  GET  /health
  GET  /v1/characters
  GET  /v1/styles
  POST /v1/comics          生成一本漫畫（分鏡 + 對白 + 圖片提示詞）
  GET  /v1/comics          列出已生成的漫畫
  GET  /v1/comics/{id}     讀一本漫畫
  POST /v1/pudding/chat    給布丁的對話橋接：把一句話轉成漫畫請求
"""
import hmac
import json
import os
import re
import uuid
import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "comics")
os.makedirs(DATA_DIR, exist_ok=True)

PORT = int(os.environ.get("PORT", "8765"))
API_KEY = os.environ.get("PUDDING_API_KEY", "")  # 有設定才檢查，沒設定就是本機 demo 模式

with open(os.path.join(BASE_DIR, "characters.json"), encoding="utf-8") as f:
    CHARACTERS_DATA = json.load(f)

CHARACTERS = {c["id"]: c for c in CHARACTERS_DATA["characters"]}
STYLES = {s["id"]: s for s in CHARACTERS_DATA["styles"]}

def now_iso():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")

def split_story(story, n):
    """把故事切成 n 格，盡量按句號 / 換行切，剩下的平均分。"""
    parts = [p.strip() for p in re.split(r"[。！？\n]+", story) if p.strip()]
    if not parts:
        parts = [story.strip() or "今天，發生了一件小事。"]
    # 如果句子比格數少，就補旁白；比格數多，就合併
    while len(parts) < n:
        parts.append("（旁白）故事繼續下去……")
    if len(parts) > n:
        # 多的句子併入最後一格
        merged = parts[:n-1] + ["。".join(parts[n-1:])]
        parts = merged
    return parts[:n]

def build_panels(title, story, character_ids, style_id, panel_count):
    style = STYLES.get(style_id, STYLES["shonen"])
    chars = [CHARACTERS[cid] for cid in character_ids if cid in CHARACTERS]
    if not chars:
        chars = [CHARACTERS["yang-yuming"], CHARACTERS["li-yichen"], CHARACTERS["lin-yiyan"]]
    char_desc = "、".join(f"{c['name']}（{c['title']}，{c['appearance']}）" for c in chars)
    sentences = split_story(story, panel_count)
    panels = []
    for i, text in enumerate(sentences, start=1):
        # 先看這格台詞提到誰，就用誰當主角，沒提到才輪流（全名或名字後兩字都算，例如 育銘）
        main_char = next((c for c in chars if c["name"] in text or c["name"][1:] in text), chars[(i-1) % len(chars)])
        panels.append({
            "panel": i,
            "character": main_char["id"],
            "character_name": main_char["name"],
            "dialogue": text,
            "narration": f"第 {i} 格：{text}",
            "image_prompt": (
                f"{style['image_prompt_suffix']}. "
                f"Panel {i}/{panel_count}, {title}. "
                f"Featuring {main_char['image_prompt']}. "
                f"Scene: {text} "
                f"Other characters: {char_desc}. "
                f"Traditional Chinese dialogue in speech bubble, Taiwan Mandarin."
            ),
            "image_prompt_zh": (
                f"{style['name']}，第 {i}/{panel_count} 格，{title}。主角：{main_char['name']}（{main_char['appearance']}）。"
                f"畫面：{text}。其他角色：{char_desc}。繁體中文對白，台灣口語。"
            ),
        })
    return panels

def save_comic(comic):
    path = os.path.join(DATA_DIR, f"{comic['id']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(comic, f, ensure_ascii=False, indent=2)
    return path

def load_comic(cid):
    path = os.path.join(DATA_DIR, f"{cid}.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # 安靜一點

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, html):
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > 100_000:
            return {}
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            return {}
        return body if isinstance(body, dict) else {}

    def check_key(self):
        if not API_KEY:
            return True
        got = self.headers.get("X-Pudding-Key") or parse_qs(urlparse(self.path).query).get("key", [""])[0]
        return hmac.compare_digest(got, API_KEY)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Pudding-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/docs"):
            html = """<!doctype html><meta charset=utf-8><title>布丁漫畫生成器 API</title>
            <body style="font-family:sans-serif;max-width:720px;margin:40px auto;padding:0 20px;line-height:1.7">
            <h1>🍮 布丁漫畫生成器 API</h1>
            <p>連到布丁的漫畫 API。預設角色是《神之覺醒：國小三神傳說》的三神。</p>
            <ul>
              <li><b>GET /health</b> — 健康檢查</li>
              <li><b>GET /v1/characters</b> — 角色表</li>
              <li><b>GET /v1/styles</b> — 風格表</li>
              <li><b>POST /v1/comics</b> — 生成漫畫</li>
              <li><b>GET /v1/comics</b> — 列出漫畫</li>
              <li><b>GET /v1/comics/{id}</b> — 讀一本漫畫</li>
            </ul>
            <pre>curl -X POST http://127.0.0.1:8765/v1/comics \\
  -H "Content-Type: application/json" \\
  -d '{"title":"放學後的裂縫","story":"放學後，育銘在操場看到一道裂縫。伊晨用火焰照亮它。奕言說，裡面有第一件神之遺物。","characters":["yang-yuming","li-yichen","lin-yiyan"],"style":"shonen","panels":4}'</pre>
            <p>完整說明見 workspace/comic-generator/README.md</p></body>"""
            return self.send_html(html)

        if path == "/health":
            return self.send_json(200, {"status": "ok", "service": "pudding-comic-generator", "version": "1.0.0", "time": now_iso(), "connected_to": "布丁 Pudding"})

        if path == "/v1/characters":
            return self.send_json(200, {"series": CHARACTERS_DATA["series"], "characters": CHARACTERS_DATA["characters"]})

        if path == "/v1/styles":
            return self.send_json(200, {"styles": CHARACTERS_DATA["styles"]})

        if path == "/v1/comics":
            if not self.check_key():
                return self.send_json(401, {"error": "unauthorized", "message": "需要正確的 X-Pudding-Key"})
            files = sorted([f[:-5] for f in os.listdir(DATA_DIR) if f.endswith(".json")], reverse=True)
            items = []
            for cid in files[:50]:
                c = load_comic(cid)
                if c:
                    items.append({"id": c["id"], "title": c["title"], "style": c["style"], "panels": c["panel_count"], "created_at": c["created_at"]})
            return self.send_json(200, {"count": len(items), "comics": items})

        m = re.match(r"^/v1/comics/([A-Za-z0-9\-_]+)$", path)
        if m:
            if not self.check_key():
                return self.send_json(401, {"error": "unauthorized", "message": "需要正確的 X-Pudding-Key"})
            comic = load_comic(m.group(1))
            if not comic:
                return self.send_json(404, {"error": "not_found", "message": f"找不到漫畫 {m.group(1)}"})
            return self.send_json(200, comic)

        return self.send_json(404, {"error": "not_found", "message": f"未知路徑 {path}"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if not self.check_key():
            return self.send_json(401, {"error": "unauthorized", "message": "需要正確的 X-Pudding-Key"})

        body = self.read_body()

        if path == "/v1/pudding/chat":
            # 布丁對話橋接：把一句話轉成漫畫請求，方便在聊天裡接 API
            raw_text = body.get("text") or body.get("message") or ""
            text = raw_text.strip()[:2000] if isinstance(raw_text, str) else ""
            if not text:
                return self.send_json(400, {"error": "bad_request", "message": "請給 text，例如：幫我畫育銘和伊晨在操場發現裂縫的四格漫畫"})
            # 簡單解析：有提到四格/六格就用那個，不然預設 4
            panels = 6 if "六格" in text or "6格" in text else 4
            chars = []
            if "育銘" in text: chars.append("yang-yuming")
            if "伊晨" in text: chars.append("li-yichen")
            if "奕言" in text: chars.append("lin-yiyan")
            if "無界" in text: chars.append("wujie")
            if not chars: chars = ["yang-yuming", "li-yichen", "lin-yiyan"]
            style = "chibi-4koma" if ("Q版" in text or "四格" in text) else "shonen"
            return self.send_json(200, {
                "reply": f"收到，布丁幫你用「{STYLES[style]['name']}」畫 {panels} 格漫畫，主角是 {'、'.join(CHARACTERS[c]['name'] for c in chars)}。",
                "suggested_request": {
                    "title": "布丁漫畫",
                    "story": text,
                    "characters": chars,
                    "style": style,
                    "panels": panels,
                },
                "next_step": "把 suggested_request POST 到 /v1/comics 就會生成分鏡",
            })

        if path == "/v1/comics":
            raw_title = body.get("title") or "布丁漫畫"
            title = raw_title.strip()[:100] if isinstance(raw_title, str) else "布丁漫畫"
            raw_story = body.get("story") or body.get("prompt") or ""
            story = raw_story.strip()[:5000] if isinstance(raw_story, str) else ""
            if not story:
                return self.send_json(400, {"error": "bad_request", "message": "請給 story（故事內容），例如：放學後，育銘在操場看到一道裂縫。"})
            raw_characters = body.get("characters")
            character_ids = [c for c in raw_characters if isinstance(c, str)] if isinstance(raw_characters, list) else ["yang-yuming", "li-yichen", "lin-yiyan"]
            raw_style = body.get("style") or "shonen"
            style_id = raw_style if isinstance(raw_style, str) else "shonen"
            if style_id not in STYLES:
                return self.send_json(400, {"error": "bad_request", "message": f"未知風格 {style_id}，可用：{', '.join(STYLES)}"})
            try:
                panel_count = int(body.get("panels") or 4)
            except Exception:
                panel_count = 4
            panel_count = max(1, min(8, panel_count))

            panels = build_panels(title, story, character_ids, style_id, panel_count)
            comic = {
                "id": str(uuid.uuid4())[:8],
                "title": title,
                "story": story,
                "style": style_id,
                "style_name": STYLES[style_id]["name"],
                "characters": character_ids,
                "panel_count": panel_count,
                "language": "zh-Hant-TW",
                "status": "ready_for_images",
                "created_at": now_iso(),
                "created_by": "布丁 Pudding",
                "note": "分鏡、對白、圖片提示詞已生成。圖片請在 Muse 裡請布丁用內建圖片生成，一格一張，或用漫畫生成器頁面繼續做。",
                "panels": panels,
            }
            save_comic(comic)
            return self.send_json(201, comic)

        return self.send_json(404, {"error": "not_found", "message": f"未知路徑 {path}"})

if __name__ == "__main__":
    # 綁 0.0.0.0 才能讓 Cloudflare Tunnel / Render / Railway 等公開部署連進來
    # 本機一樣用 http://127.0.0.1:PORT 連
    print(f"🍮 布丁漫畫生成器 API 啟動中 http://0.0.0.0:{PORT}")
    print(f"   健康檢查：curl http://127.0.0.1:{PORT}/health")
    print(f"   API Key：{'已設定（需帶 X-Pudding-Key）' if API_KEY else '未設定（本機 demo 模式）'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
