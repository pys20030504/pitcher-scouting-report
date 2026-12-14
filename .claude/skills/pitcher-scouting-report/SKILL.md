---
name: pitcher-scouting-report
description: 一鍵產生 MLB 投手球探報告（Statcast 逐球資料：球種分布、球數與左右打配球、進壘熱區、決勝球、跨季穩定性、Savant 查證）。使用者說「幫我做 ○○○ 的球探報告」「換成 ○○○ 再跑一次」「scouting report for <pitcher>」「比較某投手兩季配球」時使用。
---

# 投手球探報告

程式在 `scouting/`（相對於本專案根目錄 `第11章/`）。規格見 `scouting/PRD.md`，門檻在 `scouting/config.toml`。

## 需要的參數
- **投手**：英文全名（Savant 拼法，例如 `Kai-Wei Teng`）或 MLBAM ID。使用者給中文名時，先換成英文拼法；不確定就問。
- **主賽季**：預設最近一個已結束的例行賽季。
- **比較賽季**：預設主賽季 − 1。
- **顯示名**（選填）：報告標題用的中文名。

## 步驟

1. 環境（只需一次）：
   ```bash
   cd scouting && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
   ```
2. 產生報告（有快取就不連網；加 `--refresh` 重抓）：
   ```bash
   cd scouting && .venv/bin/python scout.py --pitcher "Kai-Wei Teng" --season 2026 --compare 2025 --name 鄧愷威
   ```
   - 印出「找不到」或「多位同名」時，把候選清單給使用者選，再改用 `--id <MLBAM>` 重跑。
3. 轉 PDF 並確認頁數是 2–4 頁：
   ```bash
   cd scouting && "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer --print-to-pdf="$PWD/reports/<名字>_<季>.pdf" "file://$PWD/reports/<名字>_<季>.html"
   .venv/bin/python -c "import pymupdf,sys;print(len(pymupdf.open(sys.argv[1])))" reports/<名字>_<季>.pdf
   ```
   把每頁轉 PNG 看一遍，確認沒有圖表重疊或被截斷。
4. 查證（必做）：
   - 報告第 4 頁的查證表會自動和 Savant Pitch Arsenal 數值比對；有 ✗ 要查原因。
   - 再開球員頁 `https://baseballsavant.mlb.com/savant-player/<id>?stats=statcast-r-pitching-mlb` 的 Pitch Tracking 表，人工比對各球種球數、使用%、MPH，結果寫進 `scouting/verify/player_page_check_<id>.md`。
5. 跑測試：`.venv/bin/python tests/test_stats.py`

## 回報給使用者
- 報告路徑（HTML + PDF）、頁數。
- 決勝球是哪一顆、跟第二名能不能明確區分、跨季是否穩定。
- 查證結果（全部 ✓，或哪幾格不符與原因）。
- 樣本不足的重點格子（例如某球種對某手打者幾乎沒投）。

## 注意
- 只用例行賽（程式已濾掉春訓/季後賽）。
- 標 † 的格子不能寫進結論或簡報重點。
- 資料限個人、非商業研究使用；對外分享前提醒使用者。
