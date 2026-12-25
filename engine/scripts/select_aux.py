# -*- coding: utf-8 -*-
"""成长策略 · 选基辅策略 v1.3（2026-12-25）

定位：辅策略。只回答「同一品种里，哪只基金更合适」，不改主策略（V2.0）任何参数、
不参与每日/每月信号与调度、不自动换基。只出评分与建议，换不换由用户拍板。

v1.3 相对 v1.1 的唯一改动：新增「到手率 / 历史业绩」维度 20 分。
  背景：只算费率会误伤——某只基金费率最低、但过去 1~3 年明显跑输同类，说明费率省下的钱
  没进到口袋（长期限购摊薄、久期错配、跟踪损耗）。v1.3 把「费率优势有没有兑现」量化：
      费率优势 = 同类中位费率 - 本基金费率
      实际超额 = 平均( 近1年超额 , 近3年年化超额 )   （相对同组中位数）
      损耗     = 费率优势 - 实际超额
      损耗 ≤0.30 → 20 分；≤0.80 → 15；≤1.50 → 8；>1.50 → 0
  证据（46 只 / 9 组）：
    - 损耗中位 0.00pt、四分位 -0.23~+0.26 → 多数基金「费率便宜 → 真到手」，费率仍是最强预测项
      （费率 vs 近1年 组内秩 -0.44）；所以业绩项不是加分引擎，只压「破损」基金。
    - 样本外（用前1年数据算损耗 → 看近1年）秩相关仅 +0.09、分档不单调
      → 「过去跑输」不预测「未来继续跑输」，不能当择时因子、更不能追涨。
      所以本项只做「体检/核验」，不做收益预测；分数高低仍由费率主导。
    - 实测：损耗 >0.8pt 的破损基金 9/46（汇添富黄金 1.18、长城短债 0.87、广发纳指 1.11、
      南方500 0.98、富国300 0.95、汇添富银行 0.85 等），v1.3 把它们压 0~12 分。

v1.3 评分卡（90 分可得 + 跟踪误差 10 挂起）：
  费率 35 ｜ 到手率(历史业绩) 20 ｜ 规模 10 ｜ 稳定性 10 ｜ 治理与交易 15
  跟踪误差 10：仍挂起（Wind 年化跟踪误差 = 指数波动率×0.5，组内极差中位 0.16pt，不具区分度）

硬门槛/提示（一票否决只提示，不自动动手）：
  红：C 类规模 < 1 亿
  黄：单季缩水 ≤ -30%；暂停申购/限购；机构占比 > 60%；经理变更未满 2 季
  黄：损耗 > 1.50pt（便宜没兑现）；注：损耗 0.80~1.50pt（到手偏弱）
  注：同类样本 < 3 只 → 业绩不计分（原油这类样本不足的品种）

用法：python engine/scripts/select_aux.py [--selftest]
数据：engine/data/select_aux_data.csv（20 行 = 10 品种 × 主/备，含 近1年/近3年/同类中位）
"""
import os
import sys
from datetime import date

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(BASE, "..", "data", "select_aux_data.csv")
TODAY = date(2026, 12, 25)

W_FEE, W_HIT, W_SIZE, W_STAB, W_GOV = 35, 20, 10, 10, 15   # 合计 90；跟踪误差 10 挂起
SIZE_RED = 1.0
SHRINK_YELLOW = -30.0
INST_YELLOW = 60.0
LOSS_YELLOW = 1.50      # 损耗 >1.50pt → 黄牌「便宜没兑现」
LOSS_NOTE = 0.80        # 损耗 0.80~1.50 → 注「到手偏弱」
MIN_PEERS = 3           # 同类样本 <3 只 → 业绩不计分
TE_OBS_ONLY = True


def _f(v):
    try:
        f = float(v)
        return None if (f != f) else f
    except Exception:
        return None


def fee_score(fee):
    """35 分制：≤0.30→35；≤0.45→30；≤0.60→26；≤0.80→19；≤1.00→12；≤1.30→7；>1.30→3"""
    for hi, sc in ((0.30, 35), (0.45, 30), (0.60, 26), (0.80, 19), (1.00, 12), (1.30, 7)):
        if fee <= hi:
            return sc
    return 3


def size_score(s):
    """10 分制：≥100亿→10；≥50→9；≥20→7；≥10→5；≥5→3；≥1→1；<1→0"""
    for hi, sc in ((100, 10), (50, 9), (20, 7), (10, 5), (5, 3), (1, 1)):
        if s >= hi:
            return sc
    return 0


def stab_score(q):
    if q is None:
        return None
    if q >= 0:
        return 10
    if q > -10:
        return 8
    if q > -20:
        return 6
    if q > -30:
        return 3
    return 0


def gov_score(limit, inst, mgr_chg):
    """三小项各 5 分：无限购=5（限购/暂停申购=0）；机构占比≤30%=5、≤60%=3、>60%=1；
    经理任职满 2 季=5、未满 2 季=2。返回 (得分, 可得权重)。"""
    got = avail = 0.0
    if limit is not None:
        got += 5 if limit == 0 else 0
        avail += 5
    if inst is not None:
        got += 5 if inst <= 30 else (3 if inst <= 60 else 1)
        avail += 5
    if mgr_chg is not None:
        got += 5 if mgr_chg == 0 else 2
        avail += 5
    return got, avail


def _ann(r):
    """累计收益率(%) → 年化(%)，按 3 年。"""
    return ((1 + r / 100.0) ** (1.0 / 3.0) - 1) * 100.0


def hit_metric(row):
    """到手率体检：返回 dict(peers, adv, excess, loss) 或 None（同类样本不足）。"""
    n = _f(row.get("同类只数"))
    fee = _f(row.get("费率合计"))
    r1 = _f(row.get("近1年"))
    m1 = _f(row.get("同类中位1年"))
    r3 = _f(row.get("近3年"))
    m3 = _f(row.get("同类中位3年"))
    mf = _f(row.get("同类中位费率"))
    if n is None or n < MIN_PEERS or None in (fee, r1, m1, mf):
        return None
    adv = mf - fee                      # 费率优势（正=比同类便宜）
    ex = [r1 - m1]                      # 近1年 实际超额
    if r3 is not None and m3 is not None:
        ex.append(_ann(r3) - _ann(m3))  # 近3年年化 实际超额
    excess = sum(ex) / len(ex)
    return dict(peers=int(n), adv=adv, excess=excess, loss=adv - excess)


def hit_score(loss):
    """20 分制：损耗 ≤0.30→20；≤0.80→15；≤1.50→8；>1.50→0"""
    if loss is None:
        return None
    if loss <= 0.30:
        return 20
    if loss <= 0.80:
        return 15
    if loss <= 1.50:
        return 8
    return 0


def is_bond_fund(row):
    name = str(row.get("全名", ""))
    return "短债" in name or "短债" in str(row.get("跟踪标的", ""))


# ---- 100 分制子项（供 lab 实验脚本比较权重用） ----
def fee_score_100(fee):
    return fee_score(fee) / 35.0 * 100


def hit_score_100(loss):
    v = hit_score(loss)
    return None if v is None else v / 20.0 * 100


def size_score_100(s):
    return size_score(s) / 10.0 * 100


def stab_score_100(q):
    v = stab_score(q)
    return None if v is None else v / 10.0 * 100


def evaluate(row):
    """返回 dict：score(0-100 按可得项归一)、coverage、gates、hit(损耗等)。"""
    fee = _f(row.get("费率合计"))
    size = _f(row.get("size_yi"))
    qoq = _f(row.get("qoq_pct"))
    limit = _f(row.get("限购状态"))
    inst = _f(row.get("机构占比"))
    mgr = _f(row.get("经理变更"))

    gates = []
    if size is not None:
        if size < SIZE_RED:
            gates.append("红:规模<1亿")
        if qoq is not None and qoq <= SHRINK_YELLOW:
            gates.append("黄:单季≤-30%")
    if limit is not None and limit != 0:
        gates.append("黄:限购/暂停申购")
    if inst is not None and inst > INST_YELLOW:
        gates.append("黄:机构占比>60%")
    if mgr is not None and mgr != 0:
        gates.append("黄:经理变更未满2季")

    hm = hit_metric(row)
    if hm is None:
        gates.append("注:同类样本不足,业绩不计分")
    else:
        if hm["loss"] > LOSS_YELLOW:
            gates.append(f"黄:便宜没兑现(损耗{hm['loss']:.2f}pt)")
        elif hm["loss"] > LOSS_NOTE:
            gates.append(f"注:到手偏弱(损耗{hm['loss']:.2f}pt)")
        r3, m3 = _f(row.get("近3年")), _f(row.get("同类中位3年"))
        if r3 is not None and m3 is not None and r3 - m3 < -2.0:
            gates.append(f"注:近3年跑输同类{r3-m3:.1f}pt")

    sec = str(row.get("份额结构", ""))
    if "LOF" in sec:
        gates.append("注:LOF无C类")
    note = str(row.get("备注", "") or "")
    if "久期" in note or "结构差异" in note:
        gates.append("注:结构差异")
    if is_bond_fund(row):
        gates.append("注:债基按成本/风险看、收益看久期")

    got = avail = 0.0
    if fee is not None:
        got += fee_score(fee); avail += W_FEE
    if size is not None:
        got += size_score(size); avail += W_SIZE
    s = stab_score(qoq)
    if s is not None:
        got += s; avail += W_STAB
    g, g_avail = gov_score(limit, inst, mgr)
    got += g; avail += g_avail
    hs = hit_score(hm["loss"]) if hm else None
    if hs is not None:
        got += hs; avail += W_HIT
    score = round(got / avail * 100, 1) if avail else None
    return dict(score=score, coverage=round(avail, 0), gates=gates, raw=got, avail=avail, hit=hm)


def run():
    df = pd.read_csv(CSV, dtype={"代码": str})
    evs = [evaluate(r) for _, r in df.iterrows()]
    print("成长策略 · 选基辅策略 v1.3 评分卡（2026-12-25）｜[辅策略，不进主策略、不自动换基]")
    print("已得项：费率35 + 到手率(历史业绩)20 + 规模10 + 稳定性10 + 治理交易15 = 90；跟踪误差 10 挂起\n")
    print(f"{'品种':<10}{'角色':<3}{'代码':<8}{'全名':<26}{'费率':>6}{'损耗pt':>7}{'评分':>7}{'覆盖':>5}  门槛提示")
    for (_, r), ev in zip(df.iterrows(), evs):
        loss = "—" if ev["hit"] is None else f"{ev['hit']['loss']:.2f}"
        print(f"{r['品种']:<10}{r['角色']:<3}{r['代码']:<8}{r['全名']:<26}{_f(r['费率合计']):>6.2f}{loss:>7}"
              f"{ev['score']:>7.1f}{ev['coverage']:>5.0f}  {'；'.join(ev['gates'])}")
    print("\n分品种结论（差 ≥5 分算占优，仅提示，不自动换基）：")
    df = df.assign(_ev=evs)
    for k, grp in df.groupby("品种", sort=False):
        if len(grp) < 2:
            continue
        a, b = grp.iloc[0], grp.iloc[1]
        sa, sb = a["_ev"]["score"], b["_ev"]["score"]
        if sa is None or sb is None:
            verdict = "数据不足"
        elif sa - sb >= 5:
            verdict = f"主占优（{a['全名']}）"
        elif sb - sa >= 5:
            verdict = f"备占优（{b['全名']}）"
        else:
            verdict = "打平"
        ga, gb = "；".join(a["_ev"]["gates"]) or "无", "；".join(b["_ev"]["gates"]) or "无"
        print(f"  {k:<10} {verdict:<28} 主[{ga}] 备[{gb}]")
    print("\n结论只作季度复核参考；主策略买卖时点与参数不受影响，换基需用户拍板且只在月末定稿日做。")


def selftest():
    assert fee_score(0.30) == 35 and fee_score(0.60) == 26 and fee_score(0.80) == 19 and fee_score(1.60) == 3
    assert size_score(100) == 10 and size_score(1.0) == 1 and size_score(0.99) == 0
    assert stab_score(-30) == 0 and stab_score(-29.9) == 3 and stab_score(0) == 10
    assert hit_score(0.30) == 20 and hit_score(0.31) == 15 and hit_score(0.80) == 15 and hit_score(0.81) == 8
    assert hit_score(1.50) == 8 and hit_score(1.51) == 0
    assert round(hit_score_100(0.10), 1) == 100.0
    r = dict(费率合计=0.5, size_yi=24.1, qoq_pct=11.5, 限购状态=0, 机构占比=47.5, 经理变更=0,
             全名="华夏沪深300ETF联接C", 份额结构="ETF联接C", 跟踪标的="沪深300", 备注="",
             近1年=-13.03, 近3年=24.24, 同类中位1年=-12.78, 同类中位3年=24.24,
             同类中位费率=0.48, 同类只数=6)
    ev = evaluate(r)
    hm = ev["hit"]
    assert hm is not None and abs(hm["loss"] - 0.10) < 0.02, hm   # 费率优势 -0.02，超额 -0.13 → 损耗≈0.10
    assert ev["raw"] == 26 + 20 + 7 + 10 + 13, ev   # 损耗 0.105 ≤0.30 → 到手满分 20
    assert ev["coverage"] == 90
    r2 = dict(r, 限购状态=1, 机构占比=75.8, 经理变更=1)
    ev2 = evaluate(r2)
    assert ev2["raw"] == 26 + 20 + 7 + 10 + 0 + 1 + 2, ev2
    assert any("限购" in g for g in ev2["gates"]) and any("机构占比" in g for g in ev2["gates"])
    r3 = dict(r, 同类只数=2)
    ev3 = evaluate(r3)
    assert ev3["hit"] is None and ev3["coverage"] == 70 and any("样本不足" in g for g in ev3["gates"]), ev3
    r4 = dict(r, 费率合计=0.55, 同类中位费率=0.95, 近1年=10.0, 同类中位1年=14.0, 近3年=60.0, 同类中位3年=72.0)
    ev4 = evaluate(r4)
    assert any("便宜没兑现" in g for g in ev4["gates"]), ev4["gates"]
    rb = dict(r, 全名="长城短债C", 跟踪标的="")
    assert any("债基" in g for g in evaluate(rb)["gates"])
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        run()
