#!/usr/bin/env python3
"""投手球探報告產生器（Statcast）。

用法：
  python scout.py --pitcher "Kai-Wei Teng" --season 2026 --compare 2025 [--name 鄧愷威] [--refresh]
  python scout.py --id 678906 --season 2026 --compare 2025

資料來源：Baseball Savant（MLB Statcast），僅供個人、非商業研究使用。
"""
import argparse, base64, datetime, io, sys, tomllib
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from scipy.ndimage import gaussian_filter

HERE = Path(__file__).resolve().parent
CFG = tomllib.loads((HERE / "config.toml").read_text())
TH, ST, VF = CFG["thresholds"], CFG["stats"], CFG["verify"]
Z = stats.norm.ppf(0.5 + ST["ci_level"] / 2)

SWING = {"swinging_strike", "swinging_strike_blocked", "foul", "foul_tip", "hit_into_play",
         "foul_bunt", "missed_bunt", "bunt_foul_tip"}
WHIFF = {"swinging_strike", "swinging_strike_blocked", "missed_bunt", "foul_tip"}
KS = {"strikeout", "strikeout_double_play"}
COUNTS = [f"{b}-{s}" for b in range(4) for s in range(3)]
GROUPS = ["打者有利", "平手", "投手有利", "兩好球"]
ZH = {"FF": "四縫線", "SI": "伸卡", "FC": "卡特", "SL": "滑球", "ST": "橫掃", "CU": "曲球",
      "KC": "彈指曲", "CH": "變速", "FS": "指叉", "SV": "滑曲", "FO": "叉指變速", "KN": "蝴蝶",
      "EP": "慢速曲", "SC": "螺旋"}
# 顏色跟著球種走（不看排名），兩季同色；色票取自 dataviz 預設類別色
COLOR = {"FF": "#257de0", "SI": "#f47230", "ST": "#00b894", "SL": "#f2a600", "CU": "#ee7fac",
         "CH": "#008a17", "FC": "#6a4ce2", "FS": "#ec4647"}


def label(pt):
    return f"{ZH.get(pt, pt)} {pt}"


def color(pt):
    return COLOR.get(pt, "#8a8a8a")


# ---------- 統計 ----------
def wilson(k, n, z=Z):
    """Wilson score interval；n=0 回傳 (nan, nan)。"""
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def two_prop_p(k1, n1, k2, n2):
    """兩比例檢定：期望值皆 ≥5 用卡方（= 兩比例 z 檢定），否則 Fisher exact。"""
    t = np.array([[k1, n1 - k1], [k2, n2 - k2]])
    if n1 == 0 or n2 == 0:
        return np.nan
    if t[:, 0].sum() == 0 or t[:, 1].sum() == 0:
        return 1.0
    _, p, _, exp = stats.chi2_contingency(t, correction=False)
    return stats.fisher_exact(t).pvalue if exp.min() < 5 else p


def welch_p(a, b):
    a, b = pd.Series(a).dropna(), pd.Series(b).dropna()
    if len(a) < 2 or len(b) < 2:
        return np.nan
    return stats.ttest_ind(a, b, equal_var=False).pvalue


def count_group(b, s):
    if s == 2:
        return "兩好球"
    return "打者有利" if b > s else "平手" if b == s else "投手有利"


# ---------- 資料 ----------
def lookup(name, season):
    from pybaseball import playerid_lookup
    parts = name.strip().split()
    first, last = " ".join(parts[:-1]), parts[-1]
    c = playerid_lookup(last, first)
    if c.empty:
        c = playerid_lookup(last, first, fuzzy=True)
        sys.exit(f"找不到「{name}」，相近的候選：\n{c[['name_first','name_last','key_mlbam','mlb_played_first','mlb_played_last']]}\n請改用 --id")
    if len(c) > 1:
        c = c[(c.mlb_played_first <= season) & (c.mlb_played_last >= season)]
    if len(c) != 1:
        sys.exit(f"「{name}」有多位同名球員，請改用 --id：\n{c[['name_first','name_last','key_mlbam','mlb_played_first','mlb_played_last']]}")
    return int(c.key_mlbam.iloc[0])


def load(pid, season, refresh=False):
    """讀逐球資料；有快取就不連網。只保留例行賽。"""
    f = HERE / "cache" / f"{pid}_{season}.csv"
    if refresh or not f.exists():
        from pybaseball import statcast_pitcher
        raw = statcast_pitcher(f"{season}-02-01", f"{season}-11-30", pid)
        if raw.empty:  # 不快取空結果，免得之後每次都讀到空檔
            sys.exit(f"MLBAM {pid} 在 {season} 年沒有投球資料（新秀或該季沒出賽？請用 --season / --compare 換賽季）")
        f.parent.mkdir(exist_ok=True)
        raw.to_csv(f, index=False)
    d = pd.read_csv(f)
    d = d[(d.game_type == "R") & d.pitch_type.notna()].copy()
    if d.empty:
        sys.exit(f"MLBAM {pid} 在 {season} 年沒有例行賽投球資料（只有春訓或季後賽？請用 --season / --compare 換賽季）")
    d["swing"] = d.description.isin(SWING)
    d["whiff"] = d.description.isin(WHIFF)
    d["csw"] = d.whiff | (d.description == "called_strike")
    d["inzone"] = d.zone <= 9
    d["k"] = d.events.isin(KS)
    d["count"] = d.balls.astype(int).astype(str) + "-" + d.strikes.astype(int).astype(str)
    d["group"] = [count_group(b, s) for b, s in zip(d.balls, d.strikes)]
    d["away"] = ((d.plate_x > 0) & (d.stand == "R")) | ((d.plate_x < 0) & (d.stand == "L"))
    d.attrs["fetched"] = datetime.date.fromtimestamp(f.stat().st_mtime).isoformat()
    return d


def arsenal(d):
    rows = []
    for pt, g in d.groupby("pitch_type"):
        sw, ooz, two = g[g.swing], g[g.zone > 9], g[g.strikes == 2]
        pa = g[g.woba_denom == 1]
        xw = pa.estimated_woba_using_speedangle.fillna(pa.woba_value)
        rows.append(dict(
            pt=pt, n=len(g), usage=len(g) / len(d), usage_ci=wilson(len(g), len(d)),
            velo=g.release_speed.mean(), spin=g.release_spin_rate.mean(),
            ivb=g.pfx_z.mean() * 12, hb=g.pfx_x.mean() * 12,
            swings=len(sw), whiffs=int(sw.whiff.sum()), whiff=sw.whiff.mean() if len(sw) else np.nan,
            whiff_ci=wilson(int(sw.whiff.sum()), len(sw)),
            csw=g.csw.mean(), zone=g.inzone.mean(),
            n_ooz=len(ooz), chase=ooz.swing.mean() if len(ooz) else np.nan,
            n2=len(two), ks=int(two.k.sum()), putaway=two.k.mean() if len(two) else np.nan,
            putaway_ci=wilson(int(two.k.sum()), len(two)),
            n_pa=len(pa), xwoba=xw.mean() if len(pa) else np.nan))
    return pd.DataFrame(rows).sort_values("n", ascending=False).set_index("pt")


def finisher(a):
    """決勝球：兩好球使用率 ≥ 門檻的球種，依 Put-away%、Whiff% 排序；第一、二名做兩比例檢定。"""
    cand = a[a.n2 / a.n2.sum() >= TH["main_pitch_usage"]].sort_values(["putaway", "whiff"], ascending=False)
    if cand.empty:
        return None
    top = cand.iloc[0]
    res = dict(pt=cand.index[0], row=top, ranking=list(cand.index), small=top.n2 < TH["min_two_strike"])
    if len(cand) > 1:
        sec = cand.iloc[1]
        p = two_prop_p(top.ks, top.n2, sec.ks, sec.n2)
        res.update(second=cand.index[1], p=p, clear=p < ST["pair_alpha"])
    else:
        res.update(second=None, p=np.nan, clear=True)
    return res


def compare(d1, d0, a1, a0):
    """跨季比較：每個球種 × 指標，回傳 (值0, 值1, p)；樣本不足 p=nan 並標記，最後做 BH 校正。"""
    rows = []
    for pt in a1.index.union(a0.index):
        g1, g0 = d1[d1.pitch_type == pt], d0[d0.pitch_type == pt]
        r1 = a1.loc[pt] if pt in a1.index else None
        r0 = a0.loc[pt] if pt in a0.index else None
        # 該季沒投這個球種：使用率與計數是 0，比率與平均是「沒有」（NaN），不是 0
        get = lambda r, c: r[c] if r is not None else (np.nan if c in ("whiff", "putaway", "velo", "spin") else 0)
        specs = [
            ("usage", get(r0, "usage"), get(r1, "usage"), len(d0) >= TH["min_pitches"] and len(d1) >= TH["min_pitches"],
             lambda: two_prop_p(len(g0), len(d0), len(g1), len(d1))),
            ("whiff", get(r0, "whiff"), get(r1, "whiff"), get(r0, "swings") >= TH["min_swings"] and get(r1, "swings") >= TH["min_swings"],
             lambda: two_prop_p(r0.whiffs, r0.swings, r1.whiffs, r1.swings)),
            ("putaway", get(r0, "putaway"), get(r1, "putaway"), get(r0, "n2") >= TH["min_two_strike"] and get(r1, "n2") >= TH["min_two_strike"],
             lambda: two_prop_p(r0.ks, r0.n2, r1.ks, r1.n2)),
            ("velo", get(r0, "velo"), get(r1, "velo"), len(g0) >= TH["min_pitches"] and len(g1) >= TH["min_pitches"],
             lambda: welch_p(g0.release_speed, g1.release_speed)),
            ("spin", get(r0, "spin"), get(r1, "spin"), len(g0) >= TH["min_pitches"] and len(g1) >= TH["min_pitches"],
             lambda: welch_p(g0.release_spin_rate, g1.release_spin_rate)),
        ]
        for m, v0, v1, ok, f in specs:
            rows.append(dict(pt=pt, metric=m, v0=v0, v1=v1, ok=ok, p=f() if ok else np.nan))
    c = pd.DataFrame(rows)
    valid = c.ok & c.p.notna()
    c["q"] = np.nan
    if valid.any():
        c.loc[valid, "q"] = stats.false_discovery_control(c.loc[valid, "p"], method="bh")
    c["verdict"] = np.where(~valid, "樣本不足", np.where(c.q < ST["fdr"], "超過隨機波動", "隨機波動內"))
    return c


def savant_arsenal(pid, season, refresh=False):
    """Savant 公開的球種用量／球速（即球員頁 Pitch Arsenal 的同一來源），存成 verify/ 檔。
    抓取成功才覆寫；失敗時沿用既有檔（可能是人工填的），沒有檔才回傳 None。"""
    f = HERE / "verify" / f"{pid}_{season}.csv"
    if refresh or not f.exists():
        try:
            from pybaseball import statcast_pitcher_arsenal_stats, statcast_pitcher_pitch_arsenal
            s = statcast_pitcher_arsenal_stats(season, minPA=1)
            s = s[s.player_id == pid][["pitch_type", "pitches", "pitch_usage", "whiff_percent", "put_away"]]
            v = statcast_pitcher_pitch_arsenal(season, minP=1, arsenal_type="avg_speed")
            v = v[v.pitcher == pid].iloc[0]
            s["velo"] = [v.get(f"{p.lower()}_avg_speed", np.nan) for p in s.pitch_type]
            f.parent.mkdir(exist_ok=True)
            s.to_csv(f, index=False)
        except Exception as e:  # 網路或介面變動：保留既有檔，沒有就標示「未查證」
            print(f"[查證] 無法取得 Savant {season} 數值：{e}" + ("；沿用既有檔" if f.exists() else ""), file=sys.stderr)
            if not f.exists():
                return None
    return pd.read_csv(f).set_index("pitch_type")


def verify_table(a, sv):
    if sv is None:
        return None
    rows = []
    for pt in a.index.union(sv.index):
        u = a.usage.get(pt, 0) * 100
        su = sv.pitch_usage.get(pt, np.nan)
        v, svv = a.velo.get(pt, np.nan), sv.velo.get(pt, np.nan)
        ok_u = abs(u - su) <= VF["usage_tol_pct"] if pd.notna(su) else False
        ok_v = abs(v - svv) <= VF["velo_tol_mph"] if pd.notna(svv) and pd.notna(v) else pd.isna(svv) and pd.isna(v)
        rows.append(dict(pt=pt, n=a.n.get(pt, 0), sn=sv.pitches.get(pt, np.nan), u=u, su=su, v=v, sv=svv,
                         ok=bool(ok_u and ok_v)))
    return pd.DataFrame(rows).set_index("pt")


# ---------- 圖 ----------
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.sans-serif": ["Arial Unicode MS", "Heiti TC", "DejaVu Sans"],
                         "axes.unicode_minus": False, "font.size": 8, "axes.edgecolor": "#bbbbbb",
                         "axes.labelcolor": "#444444", "xtick.color": "#666666", "ytick.color": "#666666"})
    return plt


def img(fig):
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=200, bbox_inches="tight")
    _plt().close(fig)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def zone_box(ax, d):
    top, bot = d.sz_top.mean(), d.sz_bot.mean()
    ax.add_patch(_plt().Rectangle((-0.83, bot), 1.66, top - bot, fill=False, lw=1, ec="#333333"))
    for i in (1, 2):
        ax.plot([-0.83 + 1.66 * i / 3] * 2, [bot, top], lw=0.4, c="#999999")
        ax.plot([-0.83, 0.83], [bot + (top - bot) * i / 3] * 2, lw=0.4, c="#999999")
    ax.set_xlim(-2, 2), ax.set_ylim(0.5, 4.5), ax.set_aspect("equal"), ax.set_xticks([]), ax.set_yticks([])


def fig_heat(d, pts):
    plt = _plt()
    fig, axs = plt.subplots(2, len(pts), figsize=(1.45 * len(pts), 3.4), squeeze=False)
    for j, pt in enumerate(pts):
        for i, (st, nm) in enumerate([("L", "對左打"), ("R", "對右打")]):
            ax, g = axs[i, j], d[(d.pitch_type == pt) & (d.stand == st)]
            if len(g) >= TH["min_heatmap"]:
                h, _, _ = np.histogram2d(g.plate_x, g.plate_z, bins=[16, 16], range=[[-2, 2], [0.5, 4.5]])
                ax.imshow(gaussian_filter(h, 1.2).T, origin="lower", extent=[-2, 2, 0.5, 4.5], cmap="Blues", aspect="auto")
                ttl = f"{label(pt)}｜{nm}\nn={len(g)}"
            else:
                ax.scatter(g.plate_x, g.plate_z, s=4, c=color(pt), alpha=0.7)
                ttl = f"{label(pt)}｜{nm}\nn={len(g)}（<{TH['min_heatmap']} 改畫散點）"
            zone_box(ax, d)
            ax.set_title(ttl, fontsize=7, color="#191919" if len(g) >= TH["min_heatmap"] else "#999999")
    fig.suptitle("進壘熱區（捕手視角；顏色越深越常投到）", fontsize=8, y=1.0)
    return img(fig)


def fig_putaway(d, pt):
    plt = _plt()
    fig, axs = plt.subplots(1, 2, figsize=(3.4, 2.1))
    for ax, (st, nm) in zip(axs, [("L", "對左打"), ("R", "對右打")]):
        g = d[(d.pitch_type == pt) & (d.strikes == 2) & (d.stand == st)]
        o, w = g[~g.whiff], g[g.whiff]
        ax.scatter(o.plate_x, o.plate_z, s=6, c="#c8c8c8", label="其他")
        ax.scatter(w.plate_x, w.plate_z, s=9, c=color(pt), label="揮空")
        zone_box(ax, d)
        small = len(g) < TH["min_two_strike"]
        ax.set_title(f"{nm} 兩好球 n={len(g)}{' † 樣本不足' if small else ''}", fontsize=7, color="#999999" if small else "#191919")
    axs[1].legend(fontsize=6, loc="upper left", bbox_to_anchor=(1.0, 1.0), frameon=False)
    return img(fig)


def fig_usage(a1, a0, s1, s0):
    plt = _plt()
    pts = list(a1.index) + [p for p in a0.index if p not in a1.index]
    fig, ax = plt.subplots(figsize=(3.5, 0.32 * len(pts) + 0.6))
    for i, pt in enumerate(pts):
        for a, off, fill in [(a0, 0.18, False), (a1, -0.18, True)]:
            if pt in a.index:
                r = a.loc[pt]
                lo, hi = r.usage_ci
                ax.plot([lo * 100, hi * 100], [i + off] * 2, c=color(pt), lw=1.5)
                ax.scatter(r.usage * 100, i + off, s=28, c=color(pt) if fill else "white", ec=color(pt), lw=1.5, zorder=3)
    ax.set_yticks(range(len(pts)), [label(p) for p in pts]), ax.invert_yaxis()
    ax.set_xlabel("使用比例 %（線段 = 95% CI）"), ax.grid(axis="x", lw=0.3, c="#dddddd")
    ax.scatter([], [], c="k", s=20, label=str(s1)), ax.scatter([], [], c="white", ec="k", s=20, label=str(s0))
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return img(fig)


def fig_movement(d, season):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(3.0, 2.9))
    for pt, g in d.groupby("pitch_type"):
        ax.scatter(g.pfx_x * 12, g.pfx_z * 12, s=5, c=color(pt), alpha=0.35, lw=0)
        ax.annotate(pt, (g.pfx_x.mean() * 12, g.pfx_z.mean() * 12), fontsize=8, ha="center",
                    va="center", color="#191919", bbox=dict(boxstyle="round,pad=0.15", fc="white", ec=color(pt), lw=1))
    ax.axhline(0, lw=0.4, c="#999999"), ax.axvline(0, lw=0.4, c="#999999")
    ax.set_xlabel("水平位移 HB（吋，捕手視角）"), ax.set_ylabel("垂直位移 IVB（吋）")
    ax.set_title(f"{season} 球種位移", fontsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return img(fig)


# ---------- 文字 ----------
def pct(x, nd=0):
    return "—" if pd.isna(x) else f"{x * 100:.{nd}f}%"


def ci(t):
    return "" if pd.isna(t[0]) else f"<small>[{t[0] * 100:.0f}–{t[1] * 100:.0f}]</small>"


def advice(d, a, fin):
    out = []
    first = d[d["count"] == "0-0"]
    if len(first) >= TH["min_pitches"]:
        top = first.pitch_type.value_counts(normalize=True)
        z = first.inzone.mean()
        act = ("首球常進好球帶，可以針對它積極出棒" if z >= 0.55 else "首球常在帶外，可以先看一球" if z <= 0.45
               else "首球大約一半進帶，沒有明顯傾向，照自己的打擊計畫")
        out.append(f"<b>第一球</b>：{pct(top.iloc[0])} 是 {label(top.index[0])}，進好球帶率 {pct(z)}（n={len(first)}）→ {act}。")
    for st, nm in [("L", "左打"), ("R", "右打")]:
        g = d[d.stand == st]
        if len(g) >= TH["min_pitches"]:
            u = g.pitch_type.value_counts(normalize=True)
            out.append(f"<b>對{nm}</b>：主力是 {label(u.index[0])}（{pct(u.iloc[0])}），其次 {label(u.index[1])}（{pct(u.iloc[1])}），n={len(g)}。")
    ahead = d[d.group == "打者有利"]
    if len(ahead) >= TH["min_pitches"]:
        u = ahead.pitch_type.value_counts(normalize=True)
        out.append(f"<b>打者有利球數</b>（1-0、2-0、3-0、2-1、3-1）：{pct(u.iloc[0])} 投 {label(u.index[0])}（n={len(ahead)}）→ 這時候可以鎖定這顆球。")
    if fin and not fin["small"]:
        pt, r = fin["pt"], fin["row"]
        g = d[(d.pitch_type == pt) & (d.strikes == 2)]
        low = (g.plate_z < g.sz_bot).mean()
        away = g.away.mean()
        out.append(f"<b>兩好球</b>：決勝球是 {label(pt)}，Put-away {pct(r.putaway)}、帶外追打率 {pct(r.chase)}；"
                   f"兩好球時有 {pct(low)} 掉到好球帶下緣以下、{pct(away)} 在外角（n={len(g)}）→ 兩好球放掉低於膝蓋的 {pt}。"
                   + ("" if fin["clear"] else f"但它和 {label(fin['second'])} 的 Put-away% 在統計上分不出高下，兩顆都要防。"))
    ok = a[a.n_pa >= TH["min_pa"]]
    if len(ok):
        w = ok.xwoba.idxmax()
        out.append(f"<b>攻擊目標</b>：{label(w)} 被打 xwOBA 最高（{ok.xwoba.max():.3f}，{int(ok.n_pa.loc[w])} 打席），是最值得出棒的球。")
    return out


def html_table(df, cols, heads, cls=None):
    h = "".join(f"<th>{x}</th>" for x in heads)
    body = ""
    for i, r in df.iterrows():
        c = f' class="{cls(r)}"' if cls else ""
        body += f"<tr{c}>" + "".join(f"<td>{f(i, r)}</td>" for f in cols) + "</tr>"
    return f"<table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>"


def usage_crosstab(d, idx, order, pts):
    t = pd.crosstab(idx, d.pitch_type)
    t = t.reindex(order).fillna(0)
    rows = ""
    for k, r in t.iterrows():
        n = int(r.sum())
        low = n < TH["min_pitches"]
        name = " · ".join(k) if isinstance(k, tuple) else k
        cells = "".join(f"<td>{pct(r.get(p, 0) / n) if n else '—'}</td>" for p in pts)
        rows += f"<tr class=\"{'low' if low else ''}\"><td class=l>{name}{' †' if low else ''}</td>{cells}<td>{n}</td></tr>"
    head = "<th></th>" + "".join(f"<th>{label(p)}</th>" for p in pts) + "<th>n</th>"
    return f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"


DEFS = [
    ("使用比例 Usage%", "該球種球數 ÷ 總球數", "總球數"),
    ("平均球速 / 轉速", "release_speed（mph）、release_spin_rate（rpm）平均", "該球種"),
    ("IVB / HB", "垂直／水平位移 pfx_z、pfx_x × 12（吋），不含重力", "該球種"),
    ("揮棒 Swing", "揮空、界外、擦棒、打進場、觸擊界外/失敗", "—"),
    ("揮空率 Whiff%", "揮空（含擦棒被捕 foul_tip）÷ 揮棒", "揮棒數"),
    ("CSW%", "（看到好球 + 揮空）÷ 總球數", "總球數"),
    ("Zone%", "進 Statcast 好球帶 zone 1–9 ÷ 總球數", "總球數"),
    ("Chase%", "帶外（zone 11–14）揮棒 ÷ 帶外球數", "帶外球數"),
    ("Put-away%", "兩好球時投出並造成三振 ÷ 兩好球時該球種球數", "兩好球球數"),
    ("xwOBA", "打席結束球：擊球用預期 wOBA，其餘（三振、保送、觸身）用實際 wOBA 權重", "打席數"),
    ("95% CI", "Wilson score 區間；中括號內為下限–上限（%）", "—"),
    ("跨季檢定", "比例：卡方/兩比例 z（期望值 <5 改 Fisher）；平均：Welch t；多重比較 BH 校正 q", "—"),
    ("† 樣本不足", f"球數 <{TH['min_pitches']}、揮棒 <{TH['min_swings']}、兩好球 <{TH['min_two_strike']}、打席 <{TH['min_pa']}", "—"),
    ("熱區圖", f"少於 {TH['min_heatmap']} 球改畫散點，不畫密度（不標 †）", "—"),
]

CANNOT = [
    "<b>不能預測下週一定這樣投</b>：這是過去的描述。對手、捕手、傷勢、新球種、比賽情境都會改變配球。",
    "<b>不是針對我們的打線</b>：資料是他面對全聯盟打者的結果，沒有依對手強弱調整。",
    "<b>† 格子沒有結論</b>：樣本不足的格子差個幾球比例就大幅變動，不能當作傾向。",
    "<b>球種標籤可能互相混淆</b>：Statcast 用演算法分類，相近球種（橫掃/滑球、伸卡/二縫線）會互相混淆；跨季差異可能來自重新分類。",
    "<b>統計顯著 ≠ 值得改變策略</b>：「超過隨機波動」只表示不太可能是運氣，不代表差距大到實戰有意義；「隨機波動內」也不代表兩季一樣，只是資料不足以區分。",
    "<b>沒涵蓋的</b>：壘上有人時的配球與牽制、投球數增加後的變化（疲勞）、比分與局數情境、捕手的配球習慣、投球節奏。",
]


def render(pid, season, comp, display, refresh=False):
    d1, d0 = load(pid, season, refresh), load(pid, comp, refresh)
    a1, a0 = arsenal(d1), arsenal(d0)
    fin1, fin0 = finisher(a1), finisher(a0)
    cmp = compare(d1, d0, a1, a0)
    ver = {s: verify_table(a, savant_arsenal(pid, s, refresh)) for s, a in [(season, a1), (comp, a0)]}
    name = display or " ".join(reversed(d1.player_name.iloc[0].split(", ")))
    last = d1.sort_values("game_date").iloc[-1]
    team = last.home_team if last.inning_topbot == "Top" else last.away_team
    hand = {"R": "右投", "L": "左投"}[d1.p_throws.iloc[0]]
    pts = list(a1.index)
    main = [p for p in pts if a1.usage[p] >= TH["main_pitch_usage"] or (fin1 and p == fin1["pt"])]

    # 球種總覽表
    lowcls = lambda r: "low" if r.n < TH["min_pitches"] else ""
    ars = html_table(a1, [
        lambda i, r: f"<span class=dot style='background:{color(i)}'></span>{label(i)}",
        lambda i, r: int(r.n),
        lambda i, r: f"{pct(r.usage, 1)} {ci(r.usage_ci)}",
        lambda i, r: f"{r.velo:.1f}", lambda i, r: f"{r.spin:.0f}",
        lambda i, r: f"{r.ivb:+.1f} / {r.hb:+.1f}",
        lambda i, r: f"{pct(r.whiff)}{' †' if r.swings < TH['min_swings'] else ''} {ci(r.whiff_ci)} <small>n={r.swings}</small>",
        lambda i, r: pct(r.csw), lambda i, r: pct(r.zone), lambda i, r: pct(r.chase),
        lambda i, r: f"{pct(r.putaway)}{' †' if r.n2 < TH['min_two_strike'] else ''} {ci(r.putaway_ci)} <small>n={r.n2}</small>",
        lambda i, r: f"{r.xwoba:.3f}{' †' if r.n_pa < TH['min_pa'] else ''}" if pd.notna(r.xwoba) else "—",
    ], ["球種", "球數", "使用% [CI]", "球速", "轉速", "IVB / HB", "Whiff% [CI]", "CSW%", "Zone%", "Chase%", "Put-away% [CI]", "xwOBA"], lowcls)

    # 左右打 Whiff
    whiff_rows = ""
    for pt in pts:
        cells = ""
        for st in ("L", "R"):
            g = d1[(d1.pitch_type == pt) & (d1.stand == st)]
            sw = g[g.swing]
            k, n = int(sw.whiff.sum()), len(sw)
            low = n < TH["min_swings"]
            cells += f"<td class=\"{'low' if low else ''}\">{len(g)}</td><td class=\"{'low' if low else ''}\">{pct(k / n) if n else '—'}{' †' if low else ''} {ci(wilson(k, n))} <small>n={n}</small></td>"
        whiff_rows += f"<tr><td class=l>{label(pt)}</td>{cells}</tr>"
    whiff_tab = ("<table><thead><tr><th></th><th>對左打 球數</th><th>對左打 Whiff%</th><th>對右打 球數</th><th>對右打 Whiff%</th></tr></thead>"
                 f"<tbody>{whiff_rows}</tbody></table>")

    hand_idx = d1.stand.map({"L": "對左打", "R": "對右打"})
    grp_tab = usage_crosstab(d1, [hand_idx, d1.group], [(h, g) for h in ("對左打", "對右打") for g in GROUPS], pts)
    cnt_tab = usage_crosstab(d1, d1["count"], COUNTS, pts)

    # 決勝球段落
    def fin_text(f, s):
        if f is None:
            return f"{s}：沒有兩好球使用率 ≥{TH['main_pitch_usage']:.0%} 的球種。"
        r = f["row"]
        t = f"{s}：<b>{label(f['pt'])}</b>，Put-away {pct(r.putaway)} {ci(r.putaway_ci)}（兩好球 {r.n2} 球）"
        if f["small"]:
            return t + " † 樣本不足，不下結論。"
        if f["second"]:
            r2 = a1.loc[f["second"]] if s == season else a0.loc[f["second"]]
            t += f"；第二名 {label(f['second'])} {pct(r2.putaway)}（{r2.n2} 球），兩者差異 p={f['p']:.2f}"
            t += "，<b>可明確區分</b>。" if f["clear"] else "，<b>統計上無法明確區分</b>。"
        return t

    stable = "—"
    if fin1 and fin0:
        same = fin1["pt"] == fin0["pt"]
        row = cmp[(cmp.pt == fin1["pt"]) & (cmp.metric == "putaway")].iloc[0]
        stable = (f"兩季決勝球{'相同' if same else '不同'}（{comp}：{label(fin0['pt'])}；{season}：{label(fin1['pt'])}）。"
                  f"{fin1['pt']} 的 Put-away% {pct(row.v0)} → {pct(row.v1)}，判定：<b>{row.verdict}</b>"
                  + (f"（p={row.p:.2f}，BH q={row.q:.2f}）。" if pd.notna(row.q) else "。"))
        if fin0["small"] or not fin1["clear"] or not fin0["clear"]:
            stable += " 至少一季的第一、二名無法明確區分或樣本不足，所以「決勝球是哪一顆」本身就不穩定，要保守解讀。"

    # 跨季比較表
    mname = {"usage": "使用%", "whiff": "Whiff%", "putaway": "Put-away%", "velo": "球速", "spin": "轉速"}
    def fmt(m, v):
        return "—" if pd.isna(v) else (f"{v:.1f}" if m == "velo" else f"{v:.0f}" if m == "spin" else pct(v, 1))
    crow = ""
    for pt in cmp.pt.unique():
        cells = ""
        for m in mname:
            r = cmp[(cmp.pt == pt) & (cmp.metric == m)].iloc[0]
            mark = {"超過隨機波動": "●", "隨機波動內": "○", "樣本不足": "†"}[r.verdict]
            q = "" if pd.isna(r.q) else " q<.01" if r.q < 0.01 else f" q={r.q:.2f}"
            cells += f"<td class=\"{'low' if r.verdict == '樣本不足' else 'sig' if mark == '●' else ''}\">{fmt(m, r.v0)}→{fmt(m, r.v1)} {mark}<small>{q}</small></td>"
        crow += f"<tr><td class=l>{label(pt)}</td>{cells}</tr>"
    cmp_tab = (f"<table><thead><tr><th>{comp}→{season}</th>" + "".join(f"<th>{v}</th>" for v in mname.values())
               + f"</tr></thead><tbody>{crow}</tbody></table>")
    nsig = int((cmp.verdict == "超過隨機波動").sum())

    # 查證表
    vhtml = ""
    for s, v in ver.items():
        if v is None:
            vhtml += f"<p>{s}：無法取得 Savant 數值，<b>未查證</b>（可人工填入 verify/{pid}_{s}.csv）。</p>"
            continue
        vrows = "".join(
            f"<tr class=\"{'' if r.ok else 'bad'}\"><td class=l>{label(i)}</td><td>{int(r.n)} / {'' if pd.isna(r.sn) else int(r.sn)}</td>"
            f"<td>{r.u:.1f} / {r.su:.1f}</td><td>{r.v:.1f} / {r.sv:.1f}</td><td>{'✓' if r.ok else '✗ 超出容許'}</td></tr>"
            for i, r in v.iterrows())
        vhtml += (f"<table><thead><tr><th>{s} 本報告 / Savant</th><th>球數</th><th>使用%</th><th>球速 mph</th><th>±{VF['usage_tol_pct']}pp / ±{VF['velo_tol_mph']}mph</th></tr></thead>"
                  f"<tbody>{vrows}</tbody></table>")
    nlow = int((a1.swings < TH["min_swings"]).sum() + (a1.n2 < TH["min_two_strike"]).sum())

    adv = "".join(f"<li>{x}</li>" for x in advice(d1, a1, fin1))
    fin_img = fig_putaway(d1, fin1["pt"]) if fin1 else ""
    defs = "".join(f"<tr><td class=l>{a}</td><td class=l>{b}</td><td class=l>{c}</td></tr>" for a, b, c in DEFS)
    cannot = "".join(f"<li>{x}</li>" for x in CANNOT)
    top3 = "、".join(f"{label(p)} {pct(a1.usage[p])}" for p in pts[:3])

    html = f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<title>{name} 球探報告 {season}</title><style>
@page{{size:A4;margin:10mm 11mm}}
*{{box-sizing:border-box}}
body{{font-family:-apple-system,"PingFang TC","Noto Sans TC",sans-serif;font-size:9.5px;line-height:1.45;color:#191919;margin:0}}
.page{{width:188mm;margin:0 auto;page-break-after:always;break-after:page}}
.page:last-child{{page-break-after:auto;break-after:auto}}
@media screen{{body{{background:#f4f4f4}} .page{{background:#fff;padding:10mm;margin:6mm auto;width:210mm;box-shadow:0 1px 4px #0002}}}}
h1{{font-size:18px;margin:0 0 2px}} h2{{font-size:12.5px;margin:10px 0 4px;border-bottom:2px solid #191919;padding-bottom:2px}}
.sub{{color:#666}} table{{border-collapse:collapse;width:100%;margin:2px 0 4px}}
th{{font-weight:600;color:#444;border-bottom:1px solid #191919;text-align:right;padding:2px 4px;white-space:nowrap}}
td{{padding:2px 4px;border-bottom:1px solid #e6e6e6;text-align:right;white-space:nowrap}}
th:first-child,td.l,.defs th{{text-align:left}} td.l{{white-space:normal}}
small{{color:#777;font-size:8px}} .low,.low td{{color:#9a9a9a;background:#f3f3f3}} .bad td{{background:#fde8e8}} .sig{{font-weight:600}}
.dot{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:4px}}
.box{{border:1.5px solid #191919;padding:6px 8px;margin:6px 0}} .row{{display:flex;gap:6mm;align-items:flex-start}}
ul{{margin:3px 0;padding-left:16px}} li{{margin:2px 0}} img{{display:block}}
.note{{color:#666;font-size:8.5px}} footer{{color:#888;font-size:8px;margin-top:6px}}
</style></head><body>

<section class="page">
<h1>{name} 球探報告</h1>
<div class="sub">{hand}｜{team}｜{season} 例行賽 {len(d1):,} 球（對左打 {(d1.stand == 'L').sum()}、對右打 {(d1.stand == 'R').sum()}）｜比較季 {comp}：{len(d0):,} 球｜MLBAM {pid}</div>
<h2>一段話結論</h2>
<p>主要球種是 {top3}。{fin_text(fin1, season)}</p>
<p>穩定性：{stable}</p>
<h2>對戰建議</h2><ul>{adv}</ul>
<div class="row"><div style="flex:1"><h2>決勝球兩好球落點</h2>
<img src="{fin_img}" style="width:95mm"><div class="note">彩色點 = 揮空；灰點 = 其他結果。捕手視角，方框為平均好球帶。</div></div>
<div style="flex:1"><h2>怎麼讀這份報告</h2><ul class="note">
<li>每個比率旁 [ ] 是 95% 信賴區間；區間越寬，數字越不可靠。</li>
<li>灰底與 † = 樣本不足（門檻見第 4 頁），<b>不下結論</b>。</li>
<li>跨季比較 ● = 差異超過隨機波動（BH 校正後 q&lt;{ST['fdr']}），○ = 在隨機波動內。</li>
<li>本季共 {nlow} 個球種指標樣本不足；跨季共 {nsig} 項差異超過隨機波動。</li></ul></div></div>
</section>

<section class="page">
<h2>球種總覽（{season}）</h2>{ars}
<div class="note">IVB / HB 為吋（捕手視角，正 = 捕手右方）。xwOBA 越低越好。</div>
<div class="row"><div><h2>使用比例與 95% CI（{comp} vs {season}）</h2><img src="{fig_usage(a1, a0, season, comp)}" style="width:90mm"></div>
<div><h2>位移分布</h2><img src="{fig_movement(d1, season)}" style="width:78mm"></div></div>
<h2>對左右打的揮空率（{season}）</h2>{whiff_tab}
</section>

<section class="page">
<h2>球數群 × 打者慣用手 配球（{season}）</h2>{grp_tab}
<div class="note">打者有利 = 1-0、2-0、3-0、2-1、3-1；平手 = 0-0、1-1；投手有利 = 0-1；兩好球 = 0-2、1-2、2-2、3-2。</div>
<h2>12 種球數配球（{season}）</h2>{cnt_tab}
<img src="{fig_heat(d1, main)}" style="width:{min(188, 37 * len(main))}mm;margin-top:4px">
</section>

<section class="page">
<h2>跨季比較：差異是否超過隨機波動</h2>{cmp_tab}
<div class="note">● 超過隨機波動（BH q&lt;{ST['fdr']}）　○ 隨機波動內　† 任一季樣本不足，不檢定。q 為 Benjamini–Hochberg 校正後 p 值。</div>
<h2>查證：與 Baseball Savant 公開數值比對</h2>{vhtml}
<div class="note">Savant 數值取自 Statcast Pitch Arsenal 排行榜（與球員頁 Pitch Arsenal 同一來源）。✗ 的常見原因：Savant 資料更新時間不同、球種重新分類、本報告只計例行賽。</div>
<h2>這份球探報告不能告訴你什麼</h2><ul>{cannot}</ul>
<h2>指標定義</h2><table class="defs"><thead><tr><th>指標</th><th>定義</th><th>分母</th></tr></thead><tbody>{defs}</tbody></table>
<footer>資料：Baseball Savant / MLB Statcast（pybaseball），抓取日 {d1.attrs['fetched']}（{season}）、{d0.attrs['fetched']}（{comp}）；僅限個人、非商業研究使用。產生時間 {datetime.date.today()}。</footer>
</section>
</body></html>"""
    out = HERE / "reports" / f"{name.replace(' ', '_')}_{season}.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def write_index():
    """reports/index.html：下拉選單一鍵切換已產生的報告，附指標定義表。每次產生報告後重寫。"""
    import re
    opts = ""
    for f in sorted((HERE / "reports").glob("*_*.html")):
        t = f.read_text(encoding="utf-8")
        name = re.search(r"<title>(.*?) 球探報告 (\d{4})</title>", t)
        pid = re.search(r"MLBAM (\d+)", t)
        if name and pid:  # 跳過不是 scout.py 產生的檔
            opts += f'<option value="{f.name}" data-h="p{pid[1]}-{name[2]}">{name[1]}（{name[2]}）</option>'
    defs = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in DEFS)
    (HERE / "reports" / "index.html").write_text(f"""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>投手球探報告</title>
<meta name="claude:search" content="MLB 投手球探報告檢視器：從下拉選單切換投手，下方顯示 Statcast 逐球資料做成的四頁報告，含球種分布、配球熱區、決勝球、跨季比較與對戰建議，頁尾附指標定義表。類似棒球分析的 scouting report。">
<style>
:root{{color-scheme:light dark;--bg:light-dark(#f4f4f4,#141517);--card:light-dark(#fff,#1e1f22);--ink:light-dark(#191919,#ececec);--line:light-dark(#ddd,#3a3b3f);--accent:#ff4f00}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;font:16px/1.55 -apple-system,"PingFang TC","Noto Sans TC",sans-serif;color:var(--ink);background:var(--bg)}}
header{{position:sticky;top:0;background:var(--card);border-bottom:3px solid var(--accent);padding:8px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:1}}
h1{{font-size:20px;margin:0 8px 0 0}} h2{{font-size:18px}}
select,button,a.btn{{font:inherit;min-height:44px;padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink);text-decoration:none;display:inline-flex;align-items:center;cursor:pointer}}
:focus-visible{{outline:3px solid var(--accent);outline-offset:2px}}
iframe{{display:block;width:100%;height:calc(100vh - 64px);border:0;background:#f4f4f4}}
section{{max-width:960px;margin:24px auto;background:var(--card);padding:16px 24px;font-size:15px}}
table{{border-collapse:collapse;width:100%}} td,th{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
code{{background:var(--bg);padding:1px 4px;overflow-wrap:anywhere}} .note{{font-size:13px;opacity:.75}}
</style></head><body>
<header><h1>投手球探報告</h1><label>投手 <select id="p">{opts}</select></label>
<a class="btn" id="open" target="_blank" rel="noopener">單獨開啟／列印</a><button id="go">指標定義</button></header>
<iframe id="f" title="球探報告"></iframe>
<section id="defs"><h2>指標定義</h2><table><thead><tr><th>指標</th><th>定義</th><th>分母</th></tr></thead><tbody>{defs}</tbody></table>
<h2>換一位投手</h2><p><code>python scout.py --pitcher "Tarik Skubal" --season 2026</code>，產生後這個選單會自動多一個選項。</p>
<p class="note">資料：Baseball Savant / MLB Statcast，僅限個人、非商業研究使用。</p></section>
<script>{{
const s=document.getElementById("p"),f=document.getElementById("f"),o=document.getElementById("open");
const show=()=>{{f.src=s.value;o.href=s.value;history.replaceState(null,"","#"+s.selectedOptions[0].dataset.h)}};
const pick=()=>{{const m=[...s.options].find(x=>"#"+x.dataset.h===location.hash);if(m)s.value=m.value}};
pick();show();
s.addEventListener("change",show);
addEventListener("hashchange",()=>{{pick();show()}});
document.getElementById("go").addEventListener("click",()=>document.getElementById("defs").scrollIntoView({{behavior:"smooth"}}));
}}</script></body></html>""", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pitcher", help='英文全名，例如 "Kai-Wei Teng"')
    ap.add_argument("--id", type=int, help="MLBAM ID（同名時使用）")
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--compare", type=int, help="比較賽季，預設 season-1")
    ap.add_argument("--name", help="報告上顯示的名字，例如 鄧愷威")
    ap.add_argument("--refresh", action="store_true", help="忽略快取重新下載")
    a = ap.parse_args()
    if not (a.pitcher or a.id):
        ap.error("需要 --pitcher 或 --id")
    pid = a.id or lookup(a.pitcher, a.season)
    comp = a.compare or a.season - 1
    print(render(pid, a.season, comp, a.name, a.refresh))
    write_index()


if __name__ == "__main__":
    main()
