# 投手球探報告：Statcast 球種與對戰分析

給球探部門的對戰報告：輸入投手名字與賽季，一鍵產出 2–4 頁球探報告。示範投手是鄧愷威（休士頓太空人），比較 2026 與 2025 例行賽；另附 Tarik Skubal、Paul Skenes、山本由伸。

**直接打開網頁：**

- [球探報告網頁](https://pys20030504.github.io/pitcher-scouting-report/scouting/reports/#p678906-2026)：上方選單一鍵換投手；每份報告含球種分布、配球熱區、決勝球、跨季比較、對戰建議、與 Savant 的查證，頁尾附指標定義表
- [簡報投影片（網頁版）](https://pys20030504.github.io/pitcher-scouting-report/%E7%AC%AC11%E7%AB%A0_%E6%8A%95%E6%89%8B%E7%90%83%E6%8E%A2%E5%A0%B1%E5%91%8A_%E7%B0%A1%E5%A0%B1.html)：方向鍵換頁，按 N 顯示講者備忘

| 檔案 | 內容 |
| --- | --- |
| [`第11章_投手球探報告_簡報.pdf`](%E7%AC%AC11%E7%AB%A0_%E6%8A%95%E6%89%8B%E7%90%83%E6%8E%A2%E5%A0%B1%E5%91%8A_%E7%B0%A1%E5%A0%B1.pdf) | 簡報 PDF（14 頁），在 GitHub 上點開即可翻閱 |
| [`scouting/reports/鄧愷威_2026.pdf`](scouting/reports/%E9%84%A7%E6%84%B7%E5%A8%81_2026.pdf) | 鄧愷威球探報告 PDF（4 頁），在 GitHub 上點開即可翻閱；其他投手的 PDF 在同一個資料夾 |
| [`第11章_投手球探報告_逐字稿.md`](%E7%AC%AC11%E7%AB%A0_%E6%8A%95%E6%89%8B%E7%90%83%E6%8E%A2%E5%A0%B1%E5%91%8A_%E9%80%90%E5%AD%97%E7%A8%BF.md) | 約 15 分鐘的口頭報告逐字稿 |
| [`scouting/PRD.md`](scouting/PRD.md) | PRD 需求規格：目標、功能、指標定義、統計方法、驗收標準、風險 |
| [`scouting/scout.py`](scouting/scout.py) | 主程式：pybaseball 擷取＋快取、交叉表、Wilson 信賴區間、跨季檢定＋BH 校正、出報告與網頁索引 |
| [`scouting/verify/`](scouting/verify/) | 與 Baseball Savant 公開數值、球員頁的人工比對紀錄 |
| [`.claude/skills/pitcher-scouting-report/`](.claude/skills/pitcher-scouting-report/SKILL.md) | Claude Code skill：用自然語言「幫我做 ○○○ 的球探報告」一鍵換投手重跑 |

## 自己重跑

```bash
cd scouting
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python scout.py --pitcher "Kai-Wei Teng" --season 2026 --compare 2025 --name 鄧愷威
```

- 產出 `scouting/reports/<名字>_<季>.html`，並更新網頁索引 `scouting/reports/index.html`（網址 `#p<MLBAM ID>-<季>` 可直接分享到某位投手）。
- 同名球員改用 `--id <MLBAM ID>`；重新下載加 `--refresh`；測試：`.venv/bin/python tests/test_stats.py`

## 資料授權

資料來自 Baseball Savant（MLB Statcast），經 [pybaseball](https://github.com/jldbc/pybaseball) 取得，**僅限個人、非商業研究使用**。逐球原始資料不放進版本庫，執行時會自動下載並快取在 `scouting/cache/`。
