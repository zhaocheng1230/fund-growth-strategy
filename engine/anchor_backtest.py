#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""锚决策回测：用「锚模型预测价」做信号，用「实际复权净值」成交与估值。

关键口径（防止马后炮）：
1. 每日 beta/alpha 用 t-1 及以前的日收益扩展窗口重估（最少 60 个观测），
   不使用 t 日基金净值；
2. 决策价 = 实际净值(t-1) × (1 + t 日预测涨跌)；
3. 成交、持仓市值、权益曲线、回撤全部用 t 日实际净值；
4. gap 与主表相同（engine/data/gap.csv；可用 --gap 切滞后口径）。
"""
import os
import sys
import argparse
import tempfile
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import growth_v20 as g  # noqa: E402

DATA = os.path.join(ROOT, 'data')
CORE = list(g.POOL)
# 与 anchor_model.json 对应的锚文件；007195 无可靠锚，用历史均值漂移
ANCHOR = {
    '005658': '000300', '005919': '000905', '007301': '512480_adj',
    '001595': '399986', '012644': '000922', '012349': 'HSTECH',
    '018044': 'NQ', '000217': '518880', '006476': 'OIL',
}
MIN_OBS = 60


def build_prediction(nav, anchors_dir=None):
    """逐日扩展窗口预测（shift 1，只用 t-1 及以前信息）。"""
    anchors_dir = anchors_dir or os.path.join(DATA, 'anchors')
    pred = pd.DataFrame(index=nav.index, columns=CORE, dtype=float)
    for c, anchor in ANCHOR.items():
        a = pd.read_csv(os.path.join(anchors_dir, f'{anchor}.csv'),
                        index_col=0, parse_dates=True)['close']
        rf = nav[c].pct_change()
        ra = a.pct_change().reindex(nav.index)
        df = pd.concat([rf.rename('f'), ra.rename('a')], axis=1, sort=True).dropna()
        cov = df['f'].expanding(min_periods=MIN_OBS).cov(df['a'])
        var = df['a'].expanding(min_periods=MIN_OBS).var()
        beta = (cov / var).shift(1)
        mean_f = df['f'].expanding(min_periods=MIN_OBS).mean().shift(1)
        mean_a = df['a'].expanding(min_periods=MIN_OBS).mean().shift(1)
        alpha = (mean_f - beta * mean_a).fillna(0.0)
        beta = beta.fillna(1.0)
        pred[c] = (alpha + beta * ra).reindex(nav.index)
    # 007195 长城短债C：无可靠锚，按历史日均漂移
    pred['007195'] = (nav['007195'].pct_change()
                      .expanding(min_periods=MIN_OBS).mean().shift(1)
                      .fillna(0.0).reindex(nav.index))
    pred = pred.fillna(0.0)
    sig = nav.shift(1) * (1 + pred)
    sig.iloc[0] = nav.iloc[0]
    sig = sig.where(nav.notna())
    return pred, sig


def _res(r):
    return {k: round(float(r[k]), 2) for k in ('tot', 'ann', 'mdd', 'calmar', 'sharpe', 'trades')}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--nav', default=os.path.join(DATA, 'pool_nav_reinv.csv'))
    ap.add_argument('--gap', default=None)
    ap.add_argument('--anchors-dir', default=None)
    args = ap.parse_args()

    nav = pd.read_csv(args.nav, index_col=0, parse_dates=True).sort_index().ffill()
    pred, sig = build_prediction(nav, args.anchors_dir)
    with tempfile.TemporaryDirectory() as td:
        sig_file = os.path.join(td, 'anchor_signal_nav.csv')
        sig.to_csv(sig_file)
        wins = [
            ('2020-2026', '2020-01-02', '2026-12-02'),
            ('2021-2026', '2021-01-04', '2026-12-02'),
            ('2024-2026', '2024-01-02', '2026-12-02'),
            ('2026', '2026-01-02', '2026-12-02'),
            ('2019-2026', '2019-01-02', '2026-12-02'),
        ]
        rows = []
        print('| 区间 | 原口径：实际收盘决策 | T+1 成交 | 锚决策 + 实际净值结算 |')
        print('|---|---:|---:|---:|')
        for nm, a, b in wins:
            base = g.run(a, b, dict(g.BASE, same_day=True, pool=CORE),
                         nav_file=args.nav, gap_file=args.gap)
            t1 = g.run(a, b, dict(g.BASE, same_day=False, pool=CORE),
                       nav_file=args.nav, gap_file=args.gap)
            anc = g.run(a, b, dict(g.BASE, same_day=True, pool=CORE),
                        nav_file=sig_file, exec_nav_file=args.nav, gap_file=args.gap)
            rb, rt, ra = _res(base), _res(t1), _res(anc)
            rows.append((nm, rb, rt, ra))
            print(f"| {nm} | {rb['tot']:+.2f}% / {rb['mdd']:.2f}% / {rb['calmar']:.2f} / {rb['trades']} 笔 "
                  f"| {rt['tot']:+.2f}% / {rt['mdd']:.2f}% / {rt['calmar']:.2f} "
                  f"| {ra['tot']:+.2f}% / {ra['mdd']:.2f}% / {ra['calmar']:.2f} / {ra['trades']} 笔 |")
    return rows


if __name__ == '__main__':
    main()
