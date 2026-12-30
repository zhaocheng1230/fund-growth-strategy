#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""锚模型校准：为每只基金拟合「锚日涨跌 → 基金净值日涨跌」的一元线性模型。

口径：r_fund(t) = alpha + beta * r_anchor(t)，普通最小二乘（OLS），日简单收益。
模型：14:30 用锚的实时涨跌预测基金当日涨跌：
      pred_pct(t) = alpha_bp/100 + beta * anchor_pct(t)
历史数据：engine/data/pool_nav_reinv.csv（复权净值，2013-08 起）
           engine/data/anchors/<anchor>.csv（锚收盘价）
输出：engine/anchor_model.json（公共仓可复现版本，样本截至净值池最后一日）
      完整样本 / 每日滚动更新由影子系统维护。
"""
import os
import json
import argparse
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')

# code: (anchor key, anchor display name, live code, source, quality)
MODEL = {
    '005658': ('000300', '沪深300指数', 'sh000300', 'tencent', 'index'),
    '005919': ('000905', '中证500指数', 'sh000905', 'tencent', 'index'),
    '007301': ('512480_adj', '半导体ETF国联安（拆分复权）', 'sh512480', 'tencent', 'etf'),
    '001595': ('399986', '中证银行指数', 'sz399986', 'tencent', 'index'),
    '012644': ('000922', '中证红利指数', 'sh000922', 'tencent', 'index'),
    '012349': ('HSTECH', '恒生科技指数', 'r_hkHSTECH', 'tencent', 'proxy_qdii'),
    '018044': ('NQ', '纳斯达克100期货', 'sina:hf_NQ', 'sina', 'proxy_qdii'),
    '000217': ('518880', '黄金ETF华安', 'sh518880', 'tencent', 'etf'),
    '006476': ('OIL', '布伦特原油', 'hf_OIL', 'tencent', 'proxy_qdii'),
    '007195': (None, '短债-无可靠锚', None, None, 'none_bond'),
}

NAMES = {
    '005658': '华夏沪深300ETF联接C', '005919': '天弘中证500ETF联接C',
    '007301': '国联安中证半导体ETF联接C', '001595': '天弘中证银行ETF联接C',
    '012644': '招商中证红利ETF联接C', '012349': '天弘恒生科技ETF联接C',
    '018044': '天弘纳斯达克100C', '000217': '华安黄金ETF联接C',
    '006476': '南方原油C', '007195': '长城短债C',
}


def fit(df):
    """OLS：y = alpha + beta*x；返回 beta, alpha, r2, 日均绝对误差(%)。"""
    x = df['a'].values
    y = df['f'].values
    beta = np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1)
    alpha = y.mean() - beta * x.mean()
    pred = alpha + beta * x
    r2 = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    mae = float(np.abs(y - pred).mean() * 100)
    return float(beta), float(alpha), float(r2), mae


def calibrate(nav_file=None, anchors_dir=None, asof=None):
    nav_file = nav_file or os.path.join(DATA, 'pool_nav_reinv.csv')
    anchors_dir = anchors_dir or os.path.join(DATA, 'anchors')
    nav = pd.read_csv(nav_file, index_col=0, parse_dates=True).sort_index().ffill()
    if asof:
        nav = nav.loc[:pd.Timestamp(asof)]
    cutoff = nav.index.max()
    out = {
        'asof': str(cutoff.date()),
        'method': 'r_fund = alpha + beta * r_anchor (OLS, daily simple returns)',
        'models': {},
    }
    rows, lines = [], [
        '| 基金代码 | 基金全名 | 锚 | 实时代码 | β | α(日, bp) | 样本数 | R² | 日均绝对误差 | 区间 |',
        '|---|---|---|---|---:|---:|---:|---:|---:|---|',
    ]
    for code, (anchor, aname, live, src, quality) in MODEL.items():
        f = nav[code].dropna()
        if anchor is None:
            r = f.pct_change().dropna()
            alpha = float(r.mean())
            m = dict(anchor=None, anchor_name=aname, live_code=None, source=None,
                     quality=quality, beta=0.0, alpha=alpha, n=int(len(r)), r2=None,
                     mae_pct=float((r - alpha).abs().mean() * 100),
                     start=str(r.index.min().date()), end=str(r.index.max().date()))
            out['models'][code] = m
            lines.append(f'| {code} | {NAMES[code]} | 无（按常数漂移） | - | 0 | '
                         f'{alpha * 1e4:.2f} | {len(r)} | - | {m["mae_pct"]:.3f}% | '
                         f'{m["start"]}~{m["end"]} |')
            continue
        a = pd.read_csv(os.path.join(anchors_dir, f'{anchor}.csv'),
                        index_col=0, parse_dates=True)['close']
        df = pd.concat([f.pct_change().rename('f'), a.pct_change().rename('a')],
                       axis=1, sort=True).dropna()
        df = df[df.index <= cutoff]
        beta, alpha, r2, mae = fit(df)
        m = dict(anchor=anchor, anchor_name=aname, live_code=live, source=src,
                 quality=quality, beta=round(beta, 4), alpha=alpha, n=int(len(df)),
                 r2=round(r2, 4), mae_pct=round(mae, 3),
                 start=str(df.index.min().date()), end=str(df.index.max().date()))
        out['models'][code] = m
        lines.append(f'| {code} | {NAMES[code]} | {aname} | {live} | {beta:.3f} | '
                     f'{alpha * 1e4:.2f} | {len(df)} | {r2:.4f} | {mae:.3f}% | '
                     f'{m["start"]}~{m["end"]} |')
    return out, '\n'.join(lines) + '\n'


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--nav', default=None, help='复权净值池，默认 engine/data/pool_nav_reinv.csv')
    ap.add_argument('--anchors-dir', default=None, help='锚历史 CSV 目录，默认 engine/data/anchors')
    ap.add_argument('--asof', default=None, help='只用到该日期（默认净值池最后一日）')
    ap.add_argument('--out', default=os.path.join(ROOT, 'anchor_model.json'))
    args = ap.parse_args()
    model, table = calibrate(args.nav, args.anchors_dir, args.asof)
    with open(args.out, 'w', encoding='utf-8') as fh:
        json.dump(model, fh, ensure_ascii=False, indent=1)
    print(table)
    print('saved', args.out)
