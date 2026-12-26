# -*- coding: utf-8 -*-
"""选基辅策略 · 「若按评分换基」年度收益影响测算（2026-12-25）

口径与声明：
- 10 个品种等权（各 10%）组成组合；每个品种取 现主基金 / 评分优选 / 等权组均。
- **S0 是 10 品种等权买入持有（每只 10%、无现金、无 gap 档位、无 MA60/止损出场，只扣换基 0.4%），
  不要与主引擎的 2026 年 +4.41%（5 只持仓 + 现金 1.3% + 30%/80% 档位 + 出场规则）并排看、更不可相减。**
- 收益率：Wind 复权单位净值增长率，近1年直接年化；近2/3年按 (1+累计)^(1/n)-1 年化。
- 换基成本：一次往返 0.4%（V2.0 单边 0.2%），只对发生切换的品种扣除，按窗口年数摊。
- **前视偏差**：评分用的是 2026-12-25 的费率/规模/治理；费率基本稳定，规模/治理会变。
  → 本测算是"事后对照"，不是可交易的样本外验证；只用来量化量级。
- 情景：S0 现主；S1 主/备二选一按 v1.1 评分换（打平不换）；S2 扩样同指数最优（含债基卡）；
        S3 六门槛过滤（同指数+C类+费率低≥0.30pt+规模≥主2倍且≥10亿+无限购+跟踪不劣化）；
        S4 只换能买的（排除限购）；S5 规模门槛放宽到 1.5 倍且 ≥10 亿（其余同 S3）。
用法：python engine/scripts/select_aux_switch_sim.py [--selftest]
输出：engine/data/select_aux_switch_sim.csv
"""
import os
import sys
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "..", "data", "select_aux_switch_sim.csv")
COST = 0.4  # 单次换基往返成本 %

# 字段：品种, 代码, 全名, 角色, v1.1评分, 近3月, 近6月, 近1年, 近2年, 近3年(累计), 限购, 规模亿, 费率
DATA = [
    ("沪深300", "005658", "华夏沪深300ETF联接C", "主", 78.8, -10.69, -19.61, -13.03, 2.97, 24.24, 0, 24.14, 0.50),
    ("沪深300", "007339", "易方达沪深300ETF联接C", "备", 91.2, -10.55, -19.39, -12.54, 3.55, 24.63, 0, 90.66, 0.40),
    ("中证500", "005919", "天弘中证500ETF联接C", "主", 62.5, -14.60, -25.60, -10.20, 14.65, 27.08, 0, 6.72, 0.80),
    ("中证500", "007029", "易方达中证500ETF联接C", "备", 93.8, -14.50, -25.60, -10.04, 15.68, 27.78, 0, 12.85, 0.30),
    ("半导体", "007301", "国联安中证全指半导体ETF联接C", "主", 50.0, -24.79, -43.33, 3.09, 41.95, 84.87, 0, 20.81, 0.85),
    ("半导体", "012630", "广发国证半导体芯片ETF联接C", "备", 43.8, -26.32, -45.98, -5.45, 27.56, 73.11, 0, 15.10, 0.90),
    ("银行", "001595", "天弘中证银行ETF联接C", "主", 65.0, 8.19, 20.05, 10.66, 21.64, 72.27, 0, 23.62, 0.80),
    ("银行", "004598", "南方中证银行ETF联接C", "备", 51.2, 8.33, 20.63, 11.17, 21.65, 71.75, 0, 2.78, 1.00),
    ("红利", "012644", "招商中证红利ETF联接C", "主", 81.2, 2.20, 9.09, 5.17, 8.50, 24.46, 0, 4.87, 0.40),
    ("红利", "007801", "大成中证红利C", "备", 51.2, 2.14, 8.97, 4.82, 7.55, 24.90, 0, 1.39, 1.00),
    ("恒生科技", "012349", "天弘恒生科技ETF联接C", "主", 63.7, -17.35, -18.99, -37.06, -25.77, -5.55, 1, 75.84, 0.80),
    ("恒生科技", "013309", "易方达恒生科技ETF联接C", "备", 76.2, -16.77, -18.32, -36.07, -25.25, -5.44, 1, 153.45, 0.55),
    ("纳指100", "018044", "天弘纳斯达克100C", "主", 63.7, -8.60, -6.59, 3.20, 17.55, 45.40, 1, 31.70, 0.80),
    ("纳指100", "006479", "广发纳斯达克100ETF联接C", "备", 45.0, -9.46, -7.84, 1.89, 15.31, 48.59, 1, 64.63, 1.20),
    ("黄金", "000217", "华安黄金ETF联接C", "主", 62.5, -15.40, -10.69, -22.45, 24.59, 57.10, 0, 280.82, 0.95),
    ("黄金", "002611", "博时黄金ETF联接C", "备", 62.5, -15.34, -10.62, -22.24, 22.75, 54.78, 0, 317.24, 0.95),
    ("黄金", "008143", "工银黄金ETF联接C", "扩样最优", 78.8, -15.26, -10.49, -21.87, 25.18, 55.83, 0, 13.76, 0.55),
    ("原油", "006476", "南方原油C", "主", 31.2, -6.70, 26.59, 71.59, 55.59, 59.07, 1, 1.29, 1.60),
    ("原油", "160723", "嘉实原油", "备", 42.5, -7.18, 24.64, 65.70, 52.38, 55.23, 1, 12.19, 1.28),
    ("短债", "007195", "长城短债C", "主", 80.0, -1.66, -1.04, 0.47, 2.69, 6.89, 1, 66.31, 0.45),
    ("短债", "010000", "（债基卡）易方达安悦超短债C", "扩样最优", 83.8, 0.27, 0.56, 1.24, 2.59, 4.87, 0, 20.46, 0.40),
]
# 注：易方达安悦超短债C 代码 006663（此处占位 010000 会在 load 时纠正）
DATA = [(d[0], "006663" if d[2].startswith("（债基卡）") else d[1], d[2].replace("（债基卡）", ""), *d[3:]) for d in DATA]
COLS = ["品种", "代码", "全名", "角色", "评分", "近3月", "近6月", "近1年", "近2年", "近3年", "限购", "规模", "费率"]


def load():
    df = pd.DataFrame(DATA, columns=COLS)
    df["年化2年"] = ((1 + df["近2年"] / 100) ** 0.5 - 1) * 100
    df["年化3年"] = ((1 + df["近3年"] / 100) ** (1 / 3) - 1) * 100
    return df


def six_gates(main, cand):
    """六门槛：同指数（同品种视为同指数）、C类、费率低≥0.30pt、规模≥主2倍且≥10亿、无限购、跟踪不劣化（数据缺，记待核）。"""
    r = {}
    r["费率差pt"] = round(main["费率"] - cand["费率"], 2)
    r["规模倍数"] = round(cand["规模"] / main["规模"], 2)
    r["同指数"] = True            # 同品种组内，视同同指数（半导体跨指数另判）
    r["费率≥0.30"] = r["费率差pt"] >= 0.30
    r["规模≥2倍且≥10亿"] = r["规模倍数"] >= 2 and cand["规模"] >= 10
    r["无限购"] = cand["限购"] == 0
    r["跟踪不劣化"] = None        # 数据缺，待核
    return r


def pick(df, variety, mode):
    g = df[df["品种"] == variety]
    main = g[g["角色"] == "主"].iloc[0]
    if mode == "S0":
        return main, "保持"
    if mode == "S1":
        pool = g[g["角色"].isin(["主", "备"])].sort_values("评分", ascending=False)
        top = pool.iloc[0]
        if top["代码"] == main["代码"] or abs(top["评分"] - g[g["角色"] == "主"]["评分"].iloc[0]) < 0.05:
            return main, "打平不换"
        return top, "评分换"
    if mode == "S2":
        # 扩样同指数最优：半导体扩样只有国证组（不同指数）→ 不换
        if variety == "半导体":
            return main, "跨指数不换"
        pool = g.sort_values("评分", ascending=False)
        top = pool.iloc[0]
        if top["代码"] == main["代码"]:
            return main, "保持"
        return top, "评分换"
    if mode == "S4":
        pool = g[g["角色"].isin(["主", "备"])].sort_values("评分", ascending=False)
        top = pool.iloc[0]
        if top["代码"] == main["代码"] or abs(top["评分"] - main["评分"]) < 0.05:
            return main, "打平不换"
        if top["限购"] != 0:
            return main, "暂停/限购不换"
        return top, "评分换"
    if mode == "S5":
        pool = g[g["代码"] != main["代码"]].sort_values("评分", ascending=False)
        for _, cand in pool.iterrows():
            r = six_gates(main, cand)
            ok_size = (cand["规模"] / main["规模"] >= 1.5) and cand["规模"] >= 10
            if r["同指数"] and r["费率≥0.30"] and ok_size and r["无限购"]:
                return cand, "门槛放宽通过"
        return main, "未过"
    if mode == "S3":
        pool = g[g["代码"] != main["代码"]].sort_values("评分", ascending=False)
        for _, cand in pool.iterrows():
            r = six_gates(main, cand)
            if r["同指数"] and r["费率≥0.30"] and r["规模≥2倍且≥10亿"] and r["无限购"]:
                return cand, "六门槛通过"
        return main, "六门槛未过"
    raise ValueError(mode)


def run():
    df = load()
    vs = list(dict.fromkeys(df["品种"]))
    rows, summary = [], {}
    for mode in ["S0", "S1", "S2", "S3", "S4", "S5"]:
        r1 = r2 = r3 = 0.0
        n_switch = 0
        for v in vs:
            f, how = pick(df, v, mode)
            cost = COST if how in ("评分换", "六门槛通过", "门槛放宽通过") else 0.0
            if cost:
                n_switch += 1
            x1, x2, x3 = f["近1年"] - cost, f["年化2年"] - cost / 2, f["年化3年"] - cost / 3
            r1 += x1 / len(vs); r2 += x2 / len(vs); r3 += x3 / len(vs)
            if mode in ("S1", "S2", "S4", "S5"):
                rows.append(dict(情景=mode, 品种=v, 换入=f["全名"], 代码=f["代码"], 动作=how,
                                 近1年=x1, 年化2年=round(x2, 2), 年化3年=round(x3, 2)))
        summary[mode] = dict(近1年=round(r1, 2), 年化2年=round(r2, 2), 年化3年=round(r3, 2), 换基数=n_switch)
    print("等权 10 品种组合 · 近1年 / 近2年年化 / 近3年年化（%，已扣换基成本 0.4%×换基品种）")
    for m, s in summary.items():
        print(f"  {m}: 近1年 {s['近1年']:+.2f} | 年化2年 {s['年化2年']:+.2f} | 年化3年 {s['年化3年']:+.2f} | 换基 {s['换基数']} 只")
    s0, s1, s2 = summary["S0"], summary["S1"], summary["S2"]
    print(f"\n影响：S1 − S0 = 近1年 {s1['近1年']-s0['近1年']:+.2f}pt、2年 {s1['年化2年']-s0['年化2年']:+.2f}pt、3年 {s1['年化3年']-s0['年化3年']:+.2f}pt")
    print(f"      S2 − S0 = 近1年 {s2['近1年']-s0['近1年']:+.2f}pt、2年 {s2['年化2年']-s0['年化2年']:+.2f}pt、3年 {s2['年化3年']-s0['年化3年']:+.2f}pt")
    for m in ("S4", "S5"):
        sm = summary[m]
        print(f"      {m} − S0 = 近1年 {sm['近1年']-s0['近1年']:+.2f}pt、2年 {sm['年化2年']-s0['年化2年']:+.2f}pt、3年 {sm['年化3年']-s0['年化3年']:+.2f}pt（换基 {sm['换基数']} 只）")
    print("\nS1（主/备二选一）分品种明细：")
    d1 = pd.DataFrame([r for r in rows if r["情景"] == "S1"])
    for _, r in d1.iterrows():
        m = df[(df["品种"] == r["品种"]) & (df["角色"] == "主")].iloc[0]
        delta = r["近1年"] - m["近1年"]
        print(f"  {r['品种']:<6} {r['动作']:<5} → {r['换入']:<22} 近1年 {r['近1年']:+.2f}%（原主 {m['近1年']:+.2f}%，差 {delta:+.2f}pt）")
    print("\nS2（扩样同指数最优）分品种明细：")
    d2 = pd.DataFrame([r for r in rows if r["情景"] == "S2"])
    for _, r in d2.iterrows():
        m = df[(df["品种"] == r["品种"]) & (df["角色"] == "主")].iloc[0]
        print(f"  {r['品种']:<6} {r['动作']:<6} → {r['换入']:<22} 近1年 {r['近1年']:+.2f}%（原主 {m['近1年']:+.2f}%，差 {r['近1年']-m['近1年']:+.2f}pt）")
    print("\nS3 六门槛逐候选检查：")
    for v in vs:
        g = df[df["品种"] == v]
        main = g[g["角色"] == "主"].iloc[0]
        for _, c in g[g["代码"] != main["代码"]].sort_values("评分", ascending=False).iterrows():
            r = six_gates(main, c)
            print(f"  {v:<6} {main['全名'][:12]} → {c['全名'][:18]}: 费率差{r['费率差pt']:+.2f}pt {'✓' if r['费率≥0.30'] else '✗'} | 规模×{r['规模倍数']} {'✓' if r['规模≥2倍且≥10亿'] else '✗'} | 无限购 {'✓' if r['无限购'] else '✗'}")
    out = pd.DataFrame([dict(情景=k, **v) for k, v in summary.items()])
    out.to_csv(OUT, index=False, encoding="utf-8-sig")
    return summary


def _scores_csv():
    """定位 v1.1→v1.3 评分对比表（ops 版同目录；仓库版在 ../data/）。"""
    for p in (os.path.join(BASE, "..", "data", "select_aux_v13_scores.csv"),
              os.path.join(BASE, "select_aux_v13_scores.csv")):
        if os.path.exists(p):
            return p
    raise FileNotFoundError("select_aux_v13_scores.csv")


def check_consistency():
    """防静默脱节：脚本内评分快照必须等于评分卡表 v11；9 组 v11 Top1 必须等于 v13 Top1。"""
    s = pd.read_csv(_scores_csv(), dtype={"代码": str})
    s["代码"] = s["代码"].str.zfill(6)
    df = load()
    hit, miss = 0, set()
    for _, r in df.iterrows():
        row = s[s["代码"] == r["代码"]]
        if row.empty:
            miss.add(r["代码"])
            continue
        hit += 1
        assert abs(float(row["v11"].iloc[0]) - r["评分"]) < 0.05, f"{r['代码']} 脚本评分 {r['评分']} != 表 v11 {row['v11'].iloc[0]}"
    # 3 只不在 46 只评分表内：007301（同指数独苗，业绩不计分）、006476 / 160723（原油同类 <3 只，样本不足不计分）
    assert miss == {"007301", "006476", "160723"}, f"评分表对不上的代码集合变了：{sorted(miss)}"
    assert hit == 18, f"评分快照对上 {hit} 只（应 18 只）"
    for g, gg in s.groupby("组"):
        t11, t13 = gg.loc[gg["v11"].idxmax(), "代码"], gg.loc[gg["v13"].idxmax(), "代码"]
        assert t11 == t13, f"{g} 组 v11 Top1 {t11} != v13 Top1 {t13}"
    return hit, s["组"].nunique()


def selftest():
    df = load()
    assert len(df) == 21 and df["品种"].nunique() == 10
    assert abs(df.loc[df["近1年"] == 71.59, "年化2年"].iloc[0] - ((1.5559) ** 0.5 - 1) * 100) < 0.01
    m = df[(df["品种"] == "沪深300") & (df["角色"] == "主")].iloc[0]
    c = df[(df["品种"] == "沪深300") & (df["角色"] == "备")].iloc[0]
    r = six_gates(m, c)
    assert r["费率差pt"] == 0.10 and not r["费率≥0.30"] and r["规模≥2倍且≥10亿"]
    hit, ngrp = check_consistency()
    print(f"selftest ok（评分快照 == 表 v11：{hit} 只；{ngrp} 组 v11 Top1 == v13 Top1）")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        run()
