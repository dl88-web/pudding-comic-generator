# 🍮 布丁漫畫生成器 API

連到布丁的漫畫 API。跟布丁聊天、或是外部程式呼叫，都用同一套邏輯。

- 預設系列：《神之覺醒：國小三神傳說》
- 預設角色：楊育銘（蒼穹之神）、李伊晨（赤炎戰神）、林奕言（命運之神）、終焉之主・無界
- 預設風格：日系少年漫畫，繁體中文、台灣口語對白
- 圖片生成：API 先產分鏡、對白、圖片提示詞，圖片再由布丁用內建圖片生成一格一張做出來（這樣角色才不會跑掉）

## 啟動

```bash
cd ~/workspace/comic-generator
python3 app.py
# http://127.0.0.1:8765
# 健康檢查：curl http://127.0.0.1:8765/health
```

不用裝任何套件，只用 Python 標準函式庫。想換 port：`PORT=9000 python3 app.py`

想加 API Key：`PUDDING_API_KEY=你的key python3 app.py`，呼叫時帶 `X-Pudding-Key: 你的key`

## API 一覽

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/health` | 健康檢查 |
| GET | `/v1/characters` | 角色表（含固定造型） |
| GET | `/v1/styles` | 風格表：shonen 日系少年漫畫 / chibi-4koma Q版四格 / cinematic 電影感分鏡 |
| POST | `/v1/comics` | 生成一本漫畫 |
| GET | `/v1/comics` | 列出漫畫 |
| GET | `/v1/comics/{id}` | 讀一本漫畫 |
| POST | `/v1/pudding/chat` | 布丁對話橋接：把一句話轉成漫畫請求 |

## 生成漫畫

```bash
curl -X POST http://127.0.0.1:8765/v1/comics \
  -H "Content-Type: application/json" \
  -d '{
    "title": "放學後的裂縫",
    "story": "放學後，育銘在操場看到一道裂縫。伊晨用火焰照亮它。奕言說，裡面有第一件神之遺物。育銘說，我們一起進去看看。",
    "characters": ["yang-yuming", "li-yichen", "lin-yiyan"],
    "style": "shonen",
    "panels": 4
  }'
```

回傳（201）：

```json
{
  "id": "a1b2c3d4",
  "title": "放學後的裂縫",
  "style": "shonen",
  "style_name": "日系少年漫畫",
  "panel_count": 4,
  "status": "ready_for_images",
  "panels": [
    {
      "panel": 1,
      "character": "yang-yuming",
      "character_name": "楊育銘",
      "dialogue": "放學後，育銘在操場看到一道裂縫",
      "image_prompt": "Japanese shonen manga style ... Panel 1/4 ...",
      "image_prompt_zh": "日系少年漫畫，第 1/4 格，放學後的裂縫。主角：楊育銘（深藍黑色短髮，藍色眼睛，藍白相間小學校服）..."
    }
  ]
}
```

`panels` 最多 8 格，最少 1 格。`characters` 用 id：`yang-yuming` / `li-yichen` / `lin-yiyan` / `wujie` / `pudding`。

## 在 Muse 裡跟布丁用（不用寫程式）

直接在聊天裡說，例如：

> 布丁，幫我畫一個四格漫畫，育銘和伊晨在操場發現裂縫

布丁就會用同一套角色設定和分鏡邏輯，先給你分鏡和對白，確認後再一格一張生成圖片。

也可以先呼叫對話橋接看解析結果：

```bash
curl -X POST http://127.0.0.1:8765/v1/pudding/chat \
  -H "Content-Type: application/json" \
  -d '{"text": "幫我畫育銘和伊晨在操場發現裂縫的四格漫畫"}'
```

## 檔案

- `app.py` — API 伺服器（標準函式庫，無依賴）
- `characters.json` — 角色與風格設定（跟動畫版一致）
- `examples/example_request.json` — 範例請求
- `examples/example_response.json` — 範例回傳
- `examples/curl.sh` — 範例 curl 指令
- `comics/` — 生成的漫畫會存成 `{id}.json`

## 下一步可以加的

1. 圖片自動生成：把 `panels[].image_prompt` 接到布丁的圖片生成，一格一張存回來
2. 公開部署：放到你的網站主機上，改成 `https://你的網域/v1/comics`，再設 `PUDDING_API_KEY`
3. Facebook 自動發：生成完直接排 09:00 / 20:00 發到你的 Facebook 個人帳號

要加哪一個，跟布丁說一聲就好。
