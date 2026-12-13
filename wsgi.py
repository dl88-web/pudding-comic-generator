"""
布丁漫畫生成器 API — PythonAnywhere WSGI 版
PythonAnywhere 免費版不用 Docker、不用綁卡，但只跑 WSGI，不跑自訂 HTTP 伺服器。
所以這個檔案把 app.py 的同一套邏輯（角色、分鏡、Key 檢查）包成 WSGI，
PythonAnywhere 的 Web App 只要指到這個檔案就能跑。

本機測試：
  python3 -m wsgiref.simple_server  # 不用，改用下面測試
  PORT=8766 python3 test_wsgi.py
或直接用 wsgiref：
  python3 -c "from wsgiref.simple_server import make_server; from wsgi import application; make_server('127.0.0.1', 8766, application).serve_forever()"
"""
import json
import os
import re
import sys
import uuid
import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

# 重用 app.py 的角色、分鏡、儲存邏輯，不用再寫一次
from app import build_panels, CHARACTERS, CHARACTERS_DATA, STYLES, load_comic, save_comic  # noqa: E402

DATA_DIR = os.path.join(BASE_DIR, "comics")
os.makedirs(DATA_DIR, exist_ok=True)
API_KEY = os.environ.get("PUDDING_API_KEY", "")


def now_iso():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def _check_key(environ):
    if not API_KEY:
        return True
    key = environ.get("HTTP_X_PUDDING_KEY", "")
    if not key:
        qs = environ.get("QUERY_STRING", "")
        m = re.search(r"(?:^|&)key=([^&]+)", qs)
        if m:
            from urllib.parse import unquote
            key = unquote(m.group(1))
    return key == API_KEY


def _json_response(start_response, code, obj):
    body = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    status = {200: "200 OK", 201: "201 Created", 400: "400 Bad Request", 401: "401 Unauthorized", 404: "404 Not Found"}.get(code, f"{code} OK")
    start_response(status, [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Access-Control-Allow-Origin", "*"),
    ])
    return [body]


def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/") or "/"

    if method == "OPTIONS":
        start_response("204 No Content", [
            ("Access-Control-Allow-Origin", "*"),
            ("Access-Control-Allow-Headers", "Content-Type, X-Pudding-Key"),
            ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
        ])
        return [b""]

    if method == "GET" and path in ("/", "/docs"):
        html = """<!doctype html><meta charset=utf-8><title>布丁漫畫生成器 API</title>
        <body style="font-family:sans-serif;max-width:720px;margin:40px auto;padding:0 20px;line-height:1.7">
        <h1>🍮 布丁漫畫生成器 API</h1>
        <p>連到布丁的漫畫 API。預設角色是《神之覺醒：國小三神傳說》的三神。跑在 PythonAnywhere。</p>
        <ul><li><b>GET /health</b></li><li><b>GET /v1/characters</b></li><li><b>GET /v1/styles</b></li>
        <li><b>POST /v1/comics</b></li><li><b>GET /v1/comics</b></li><li><b>GET /v1/comics/{id}</b></li></ul></body>"""
        body = html.encode("utf-8")
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body)))])
        return [body]

    if method == "GET" and path == "/health":
        return _json_response(start_response, 200, {"status": "ok", "service": "pudding-comic-generator", "version": "1.0.0", "time": now_iso(), "connected_to": "布丁 Pudding", "host": "pythonanywhere"})

    if method == "GET" and path == "/v1/characters":
        return _json_response(start_response, 200, {"series": CHARACTERS_DATA["series"], "characters": CHARACTERS_DATA["characters"]})

    if method == "GET" and path == "/v1/styles":
        return _json_response(start_response, 200, {"styles": CHARACTERS_DATA["styles"]})

    if method == "GET" and path == "/v1/comics":
        if not _check_key(environ):
            return _json_response(start_response, 401, {"error": "unauthorized", "message": "需要正確的 X-Pudding-Key"})
        files = sorted([f[:-5] for f in os.listdir(DATA_DIR) if f.endswith(".json")], reverse=True)
        items = []
        for cid in files[:50]:
            c = load_comic(cid)
            if c:
                items.append({"id": c["id"], "title": c["title"], "style": c["style"], "panels": c["panel_count"], "created_at": c["created_at"]})
        return _json_response(start_response, 200, {"count": len(items), "comics": items})

    m = re.match(r"^/v1/comics/([A-Za-z0-9\-_]+)$", path)
    if method == "GET" and m:
        if not _check_key(environ):
            return _json_response(start_response, 401, {"error": "unauthorized", "message": "需要正確的 X-Pudding-Key"})
        comic = load_comic(m.group(1))
        if not comic:
            return _json_response(start_response, 404, {"error": "not_found", "message": f"找不到漫畫 {m.group(1)}"})
        return _json_response(start_response, 200, comic)

    # POST：讀 body，上限 100KB，型別檢查跟 app.py 一致
    body_obj = {}
    if method == "POST":
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except Exception:
            length = 0
        if length > 100_000:
            return _json_response(start_response, 400, {"error": "bad_request", "message": "請求太大，上限 100KB"})
        raw = environ["wsgi.input"].read(length) if length > 0 else b""
        try:
            body_obj = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            body_obj = {}
        if not isinstance(body_obj, dict):
            body_obj = {}

    if method == "POST" and path == "/v1/pudding/chat":
        raw_text = body_obj.get("text") or body_obj.get("message") or ""
        text = raw_text.strip()[:2000] if isinstance(raw_text, str) else ""
        if not text:
            return _json_response(start_response, 400, {"error": "bad_request", "message": "請給 text，例如：幫我畫育銘和伊晨在操場發現裂縫的四格漫畫"})
        panels = 6 if "六格" in text or "6格" in text else 4
        chars = []
        if "育銘" in text:
            chars.append("yang-yuming")
        if "伊晨" in text:
            chars.append("li-yichen")
        if "奕言" in text:
            chars.append("lin-yiyan")
        if "無界" in text:
            chars.append("wujie")
        if not chars:
            chars = ["yang-yuming", "li-yichen", "lin-yiyan"]
        style = "chibi-4koma" if ("Q版" in text or "四格" in text) else "shonen"
        return _json_response(start_response, 200, {
            "reply": f"收到，布丁幫你用「{STYLES[style]['name']}」畫 {panels} 格漫畫，主角是 {'、'.join(CHARACTERS[c]['name'] for c in chars)}。",
            "suggested_request": {"title": "布丁漫畫", "story": text, "characters": chars, "style": style, "panels": panels},
            "next_step": "把 suggested_request POST 到 /v1/comics 就會生成分鏡",
        })

    if method == "POST" and path == "/v1/comics":
        if not _check_key(environ):
            return _json_response(start_response, 401, {"error": "unauthorized", "message": "需要正確的 X-Pudding-Key"})
        raw_title = body_obj.get("title")
        title = raw_title.strip()[:100] if isinstance(raw_title, str) else "布丁漫畫"
        raw_story = body_obj.get("story") or body_obj.get("prompt") or ""
        story = raw_story.strip()[:5000] if isinstance(raw_story, str) else ""
        if not story:
            return _json_response(start_response, 400, {"error": "bad_request", "message": "請給 story（故事內容）"})
        raw_characters = body_obj.get("characters")
        character_ids = [c for c in raw_characters if isinstance(c, str)] if isinstance(raw_characters, list) else ["yang-yuming", "li-yichen", "lin-yiyan"]
        raw_style = body_obj.get("style")
        style_id = raw_style if isinstance(raw_style, str) else "shonen"
        if style_id not in STYLES:
            return _json_response(start_response, 400, {"error": "bad_request", "message": f"未知風格 {style_id}，可用：{', '.join(STYLES)}"})
        try:
            panel_count = int(body_obj.get("panels") or 4)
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
            "note": "分鏡、對白、圖片提示詞已生成。圖片請在 Muse 裡請布丁用內建圖片生成，一格一張。",
            "panels": panels,
        }
        save_comic(comic)
        return _json_response(start_response, 201, comic)

    return _json_response(start_response, 404, {"error": "not_found", "message": f"未知路徑 {path}"})
