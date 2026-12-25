# -*- coding: utf-8 -*-
"""选基辅策略 · 债基（短债/超短债）专用筛选卡 v1.0（2026-12-25）

为什么另做一张卡：46 只历史业绩验证显示，短债的评分（费率+规模+治理）与收益
组内秩相关 −0.56（近1年），纯费率对收益几乎无预测力；收益差异主要来自久期与信用，
且 5 只短债久期 0.37–1.08 年、近1年收益 0.47–1.49%，关系不单调（秩相关 +0.20）。
→ 本卡只做「工具筛选」：能不能当闲钱替代（成本/清盘/限购/机构赎回冲击/久期风险），
  不预测收益，不参与主策略参数，不自动换基。

评分（100）：
  规模 25（防清盘/流动性）
  费率 20（成本）
  机构占比 15（防大额赎回冲击）
  申赎状态 15（能否买进）
  久期适中度 25（以 0.5 年为中心；越短收益越薄，越长利率风险越大）
硬门槛/提示（只提示不自动动手）：
  红：C 类规模 < 1 亿；单季缩水 ≤ −30%
  黄：限购/暂停申购；机构占比 > 60%；久期 > 1.0 年或 < 0.25 年
  异动：近 3 月收益为负且同期同组其它短债为正 → 个基异动待查
用法：python engine/scripts/select_aux_bond.py [--selftest]
"""
import os
import sys
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(BASE, "..", "data", "select_aux_bond_data.csv")


def size_score(s):
    for hi, sc in ((50, 25), (20, 20), (10, 15), (5, 10), (2, 6), (1, 3)):
        if s >= hi:
            return sc
    return 0


def fee_score(f):
    for hi, sc in ((0.40, 20), (0.50, 16), (0.60, 12), (0.80, 8), (1.00, 5)):
        if f <= hi:
            return sc
    return 2


def inst_score(i):
    for hi, sc in ((30, 15), (60, 10), (75, 5)):
        if i <= hi:
            return sc
    return 2


def limit_score(lim):
    return 15 if lim == 0 else 8


def dur_score(d):
    dev = abs(d - 0.5)
    for hi, sc in ((0.15, 25), (0.30, 20), (0.50, 15), (0.70, 10)):
        if dev <= hi:
            return sc
    return 5


def evaluate(r):
    got = size_score(r["size_yi"]) + fee_score(r["费率合计"]) + inst_score(r["机构占比"]) + limit_score(r["限购状态"]) + dur_score(r["久期"])
    gates = []
    if r["size_yi"] < 1:
        gates.append("红:规模<1亿")
    if r["qoq_pct"] <= -30:
        gates.append("黄:单季≤-30%")
    if r["限购状态"] != 0:
        gates.append("黄:限购/暂停申购")
    if r["机构占比"] > 60:
        gates.append("黄:机构占比>60%")
    if r["久期"] > 1.0 or r["久期"] < 0.25:
        gates.append("黄:久期偏离")
    return round(got, 1), gates


def run():
    df = pd.read_csv(CSV, dtype={"代码": str})
    print("选基辅策略 · 债基专用筛选卡 v1.0（2026-12-25）｜只筛工具属性，不预测收益\n")
    rows = []
    for _, r in df.iterrows():
        sc, g = evaluate(r)
        rows.append((r["全名"], r["代码"], r["费率合计"], r["size_yi"], r["机构占比"], r["久期"], sc, "；".join(g) or "无"))
    rows.sort(key=lambda x: -x[6])
    print(f"{'基金':<22}{'代码':<8}{'费率':>5}{'规模亿':>8}{'机构%':>7}{'久期年':>7}{'评分':>6}  门槛提示")
    for x in rows:
        print(f"{x[0]:<22}{x[1]:<8}{x[2]:>5.2f}{x[3]:>8.1f}{x[4]:>7.1f}{x[5]:>7.2f}{x[6]:>6.1f}  {x[7]}")
    # 异动检测：近3月为负而组内中位数为正
    med3 = df["近3月"].median()
    anom = df[(df["近3月"] < 0) & (med3 > 0)]
    if len(anom):
        print("\n异动提示（近3月为负、同期同类中位 %.2f%% 为正）：" % med3)
        for _, r in anom.iterrows():
            print(f"  {r['全名']}（{r['代码']}）近3月 {r['近3月']:+.2f}%、近6月 {r['近6月']:+.2f}%（同类近3月中位 {med3:+.2f}%）— 个基异动待查（非债市普跌）")
    print("\n结论：本卡只用于短债工具的准入与提示；主基金不自动换，换不换由用户拍板。")


def selftest():
    assert size_score(50) == 25 and size_score(1.0) == 3 and size_score(0.99) == 0
    assert fee_score(0.40) == 20 and fee_score(1.1) == 2
    assert inst_score(30) == 15 and inst_score(60) == 10 and inst_score(76) == 2
    assert dur_score(0.50) == 25 and dur_score(0.79) == 20 and dur_score(1.08) == 10 and dur_score(0.24) == 20 and dur_score(1.3) == 5
    r = dict(费率合计=0.45, size_yi=66.31, qoq_pct=9.0, 机构占比=75.84, 限购状态=1, 久期=0.455)
    sc, g = evaluate(r)
    assert sc == 25 + 16 + 2 + 8 + 25, sc
    assert any("机构占比" in x for x in g) and any("限购" in x for x in g)
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        run()
