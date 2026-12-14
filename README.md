# 投手球探報告：Statcast 球種與對戰分析

輸入投手名字與賽季，一鍵產出 2–4 頁球探報告：球種分布、球數／左右打配球、進壘熱區、決勝球、跨季比較（含信賴區間與 BH 校正）、與 Baseball Savant 公開數值的查證、「這份報告不能告訴你什麼」，以及指標定義表。

示範投手：鄧愷威（Kai-Wei Teng），2026 vs 2025；另附 Tarik Skubal、Paul Skenes、山本由伸。

**線上檢視：** https://claude.ai/artifact/HQ7AWSPMAv5JZfXytPXTGS#p678906-2026 （上方選單切換投手，頁尾有指標定義表）

**課堂簡報：** https://claude.ai/artifact/62zgErZHvWDWEsLLTdhNpV （方向鍵換頁，按 N 顯示講者備忘；逐字稿見 `第11章_投手球探報告_逐字稿.md`）

## 快速開始

```bash
cd scouting
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scout.py --pitcher "Kai-Wei Teng" --season 2026 --compare 2025 --name 鄧愷威
```

- 產出 `scouting/reports/<名字>_<季>.html`，並更新網頁索引 `scouting/reports/index.html`（下拉選單切換投手，網址 `#p<MLBAM ID>-<季>` 可直接分享到某位投手）。
- 同名球員：改用 `--id <MLBAM ID>`。重新下載：加 `--refresh`。
- 測試：`.venv/bin/python tests/test_stats.py`

## 檔案

| 路徑 | 內容 |
|---|---|
| `scouting/PRD.md` | 需求規格 |
| `scouting/scout.py` | 抓資料、快取、統計、出報告與網頁索引 |
| `scouting/config.toml` | 樣本門檻、信賴水準、查證容許誤差 |
| `scouting/reports/` | 報告 HTML / PDF、網頁索引、圖檔 |
| `scouting/verify/` | Savant 公開值與球員頁人工比對紀錄 |
| `.claude/skills/pitcher-scouting-report/` | Claude Skill：用自然語言換投手重跑 |
| `第11章_投手球探報告_簡報.html` | 課堂簡報（方向鍵換頁，N 顯示備忘） |
| `第11章_投手球探報告_逐字稿.md` / `.html` | 口頭報告逐字稿 |

## 資料授權

資料來自 Baseball Savant（MLB Statcast），經 [pybaseball](https://github.com/jldbc/pybaseball) 取得，**僅限個人、非商業研究使用**。逐球原始資料不放進版本庫，執行時會自動下載並快取在 `scouting/cache/`。
