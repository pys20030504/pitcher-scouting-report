# 第11章 投手球探報告：給 Claude 的專案說明

用 Baseball Savant 的 Statcast 逐球資料，一鍵產生 MLB 投手球探報告（2–4 頁 HTML／PDF）。
規格在 `scouting/PRD.md`；一鍵換投手的完整步驟在 `.claude/skills/pitcher-scouting-report/SKILL.md`，照它做。
斜線指令版 `.claude/commands/scout.md`（`/scout`）跑同一支程式，結果相同；改流程時兩份要一起改。

## 溝通
- 一律用繁體中文回覆，盡量不夾英文；網址、指令、檔名維持原樣。

## 結構
- `scouting/scout.py`：主程式，抓資料 → 分析 → 出報告，並重建網頁索引 `scouting/reports/index.html`
- `scouting/config.toml`：樣本門檻、信賴水準、錯誤發現率、查證容許誤差；改門檻只改這裡
- `scouting/tests/test_stats.py`：測試
- `scouting/reports/`：各投手報告（HTML＋PDF）、`figures/` 是簡報用圖
- `scouting/verify/`：與 Savant 的比對值與人工核對紀錄
- `scouting/cache/`：逐球原始資料快取，不進版本庫，可重新下載
- 最上層：簡報（HTML＋PDF）、`index.html`（網站首頁，自動轉到報告網頁）、`README.md`

## 常用指令（在 `scouting/` 底下執行）
```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scout.py --pitcher "Kai-Wei Teng" --season 2026 --compare 2025 --name 鄧愷威
.venv/bin/python tests/test_stats.py
```
- 同名球員改用 `--id <MLBAM ID>`；重新下載加 `--refresh`。
- 重出 HTML 後要重轉 PDF，並確認是 2–4 頁（步驟見 Skill）。

## 規則
- 只用例行賽（`game_type == "R"`）；揮空含 `foul_tip`，這樣才會和 Savant 一致。
- 每個比率都附樣本數與信賴區間；標 † 的樣本不足格子，不能寫進結論或簡報重點。
- 數字改動後要和 Savant 查證；查證表出現 ✗ 要查出原因。
- 逐字稿（`第11章_*逐字稿.*`）只留本機，不上傳；使用者原有的照片與筆記也不上傳（見 `.gitignore`）。
- 推到 `main` 就會更新公開網站 https://pys20030504.github.io/pitcher-scouting-report/ ，上傳前先確認內容。
- 資料僅限個人、非商業研究使用。
