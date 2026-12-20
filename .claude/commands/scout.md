---
description: 斜線指令版的投手球探報告：/scout 投手 主賽季 [比較賽季]，產出與技能相同的報告
argument-hint: <投手英文全名或 MLBAM ID> <主賽季> [比較賽季] [中文顯示名]
allowed-tools: Bash(cd:*), Bash(.venv/bin/python:*), Bash(uv:*), Read
---

用斜線指令產生投手球探報告。跟技能 `pitcher-scouting-report` 跑同一支 `scouting/scout.py`、讀同一份 `scouting/config.toml`，所以同一位投手、同一組賽季，產出的報告和技能版相同（只有頁尾的「產生時間」會是當天日期）。

這次的參數：`$ARGUMENTS`

## 1. 解析參數
- 投手：英文全名（Savant 拼法，例如 `Kai-Wei Teng`），或純數字的 MLBAM ID。給中文名就先換成英文拼法，不確定就停下來問。
- 主賽季：必填；比較賽季：沒給就用主賽季減一。
- 中文顯示名：選填，用在報告標題與檔名。

## 2. 產生報告（在 `scouting/` 底下）
沒有 `.venv` 才先安裝：`uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt`

```bash
.venv/bin/python scout.py --pitcher "<英文全名>" --season <主賽季> --compare <比較賽季> --name <中文顯示名>
```
- 用 ID 時把 `--pitcher "<英文全名>"` 換成 `--id <MLBAM ID>`。
- 印出「多位同名」就把候選清單給使用者選，改用 `--id` 重跑；印出「沒有資料」就照實回報，不要換賽季硬跑。
- 有快取就不連網；只有使用者要求時才加 `--refresh`。

## 3. 轉 PDF 並檢查頁數
```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-pdf-header-footer --print-to-pdf="$PWD/reports/<檔名>.pdf" "file://$PWD/reports/<檔名>.html"
.venv/bin/python -c "import pymupdf,sys;print(len(pymupdf.open(sys.argv[1])))" reports/<檔名>.pdf
```
頁數必須是 2–4 頁，不是就回報，不要自行改版面。

## 4. 查證與測試
- 打開報告第 4 頁的查證表：全部 ✓ 才算過；有 ✗ 要找出原因再回報。
- 跑 `.venv/bin/python tests/test_stats.py`，要看到「all tests passed」。

## 5. 用中文回報（不要夾英文）
- 報告的 HTML、PDF 路徑與頁數；網頁索引 `reports/index.html` 已自動多出這位投手。
- 決勝球是哪一顆，和第二名能不能明確區分；跨季是否穩定。
- 查證結果；樣本不足（標 †）的重點格子，這些格子不能寫成結論。
