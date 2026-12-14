"""統計與定義的自我檢查：python tests/test_stats.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scout  # noqa: E402

# Wilson 95%：5/10 的公認值約 [0.237, 0.763]；0/10 下限為 0
lo, hi = scout.wilson(5, 10)
assert abs(lo - 0.2366) < 1e-3 and abs(hi - 0.7634) < 1e-3, (lo, hi)
assert scout.wilson(0, 10)[0] == 0 and np.isnan(scout.wilson(0, 0)[0])

# 兩比例：相同比例 p≈1；明顯不同 p 很小；小樣本走 Fisher（不出錯）
assert scout.two_prop_p(50, 100, 50, 100) > 0.99
assert scout.two_prop_p(80, 100, 20, 100) < 1e-10
assert 0 <= scout.two_prop_p(1, 5, 4, 5) <= 1
assert scout.two_prop_p(0, 10, 0, 10) == 1.0

# 球數分群
assert [scout.count_group(b, s) for b, s in [(0, 0), (0, 1), (3, 1), (3, 2), (1, 1)]] == \
       ["平手", "投手有利", "打者有利", "兩好球", "平手"]

# 沒有例行賽資料的季（新秀的前一年、只有春訓）：要清楚退出，不是 KeyError
fake = scout.HERE / "cache" / "0_1900.csv"
fake.write_text("game_type,pitch_type\nS,FF\n")
try:
    scout.load(0, 1900)
    raise AssertionError("空賽季應該 sys.exit")
except SystemExit as e:
    assert "1900" in str(e)
finally:
    fake.unlink()

# --refresh 抓 Savant 失敗時，不可刪掉既有（可能人工填的）查證檔
import pybaseball  # noqa: E402
vf = scout.HERE / "verify" / "0_1900.csv"
vf.write_text("pitch_type,pitches,pitch_usage,whiff_percent,put_away,velo\nFF,10,100.0,20.0,10.0,95.0\n")
orig = pybaseball.statcast_pitcher_arsenal_stats
pybaseball.statcast_pitcher_arsenal_stats = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline"))
try:
    sv = scout.savant_arsenal(0, 1900, refresh=True)
    assert vf.exists() and sv.velo["FF"] == 95.0
finally:
    pybaseball.statcast_pitcher_arsenal_stats = orig
    vf.unlink()

# 快取在的話，用鄧愷威 2026 對 Savant 公開值做回歸檢查（已人工核對過）
if (scout.HERE / "cache" / "678906_2026.csv").exists():
    d = scout.load(678906, 2026)
    a = scout.arsenal(d)
    assert a.n["ST"] == 448 and round(a.usage["ST"] * 100, 1) == 35.4
    assert round(a.whiff["CU"] * 100, 1) == 40.0 and round(a.putaway["CU"] * 100, 1) == 29.3

    # 跨季比較：某季沒投的球種，比率要是 NaN（顯示「—」）且判「樣本不足」；其他格要有 BH q 值
    d_no_cu = d[d.pitch_type != "CU"]
    c = scout.compare(d_no_cu, d, scout.arsenal(d_no_cu), a).set_index(["pt", "metric"])
    assert c.loc[("CU", "usage"), "v1"] == 0
    for m in ("whiff", "putaway", "velo", "spin"):
        assert np.isnan(c.loc[("CU", m), "v1"]) and c.loc[("CU", m), "verdict"] == "樣本不足", m
    assert c.q.notna().sum() > 0 and set(c.verdict) <= {"樣本不足", "超過隨機波動", "隨機波動內"}


# 網頁索引：每份報告一個選項，hash 只用 ASCII
scout.write_index()
idx = (scout.HERE / "reports" / "index.html").read_text(encoding="utf-8")
n_rep = len([f for f in (scout.HERE / "reports").glob("*_*.html")])
assert idx.count("<option ") == n_rep, (idx.count("<option "), n_rep)
import re  # noqa: E402
assert all(re.fullmatch(r"p\d+-\d{4}", h) for h in re.findall(r'data-h="([^"]+)"', idx))
print("all tests passed")
