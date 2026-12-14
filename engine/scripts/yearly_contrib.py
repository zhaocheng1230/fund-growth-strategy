# -*- coding: utf-8 -*-
"""逐年贡献表（V2.0，同日成交口径）
用法：python engine/scripts/yearly_contrib.py [--start 2020-01-02] [--end 2026-12-02] [--json]

做法（可复核）：
  1. 用 engine/growth_v20.py 跑一次全程，trace 出每日 eq 与持仓权重；
  2. 当日组合收益 ≈ Σ(上一日各标的权重 × 当日标的收益) + 现金权重 × 现金日息 + 残差；
     残差 = 卖出摩擦（0.2%/笔）+ 权重漂移 + 再平衡时点差，单独列出不藏；
  3. 逐年汇总每个标的的贡献（pt）、现金贡献（pt）、残差（pt），与当年实际收益对账。

注意：
  - hold 是「日终权重」，所以 t 日贡献用 t−1 日权重乘 t 日收益；现金日息按 1.3%/252 近似，
    引擎只在非决策日计息，差异进残差（实测 <0.05pt/年）。
  - 分年的 pt 不能直接相加（后一年的 1pt 比前一年大），七年汇总按起始本金折算。
  - 本表的「年」是**连续路径切片**，它与「每年独立起跑」的年度数字不同：
    连续路径带着上年末持仓进新年。2026 年两者差 5.7pt，原因就是 1 月那波在独立起跑的建仓之前已经发生。
前置：先跑 python engine/scripts/build_nav.py 生成 engine/data/pool_nav.csv
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import growth_v20 as g

NAMES = {'005658': '华夏沪深300ETF联接C', '005919': '天弘中证500ETF联接C',
         '007301': '国联安中证半导体ETF联接C', '001595': '天弘中证银行ETF联接C',
         '012644': '招商中证红利ETF联接C', '012349': '天弘恒生科技ETF联接C',
         '018044': '天弘纳斯达克100C', '000217': '华安黄金ETF联接C',
         '006476': '南方原油C', '007195': '长城短债C'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default='2020-01-02')
    ap.add_argument('--end', default='2026-12-02')
    ap.add_argument('--data-dir', default=None)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    ddir = a.data_dir or os.path.join(g.ROOT, 'data')
    if not os.path.exists(os.path.join(ddir, 'pool_nav.csv')):
        print('缺少 %s/pool_nav.csv：先跑 python engine/scripts/build_nav.py（维一直基金公开接口）' % ddir)
        return 1

    P, _, _, _, _, GAP = g.load(data_dir=a.data_dir)
    cfg = dict(g.BASE, same_day=True)
    r, s, cur, trades = g.run(a.start, a.end, cfg, trace=True, data_dir=a.data_dir)

    df = pd.DataFrame(cur)
    df['d'] = pd.to_datetime(df['d'])
    df = df.set_index('d')
    hold = pd.DataFrame(list(df['hold']), index=df.index).fillna(0.0)
    hold = hold.reindex(P.loc[a.start:a.end].index).fillna(0.0)
    eq = df['eq']
    ret = P.loc[a.start:a.end].pct_change()

    cash_d = 1.013 ** (1 / 252) - 1
    tr = pd.DataFrame(trades)
    tr['d'] = pd.to_datetime(tr['d'])
    tr['y'] = tr['d'].dt.year

    detail = {}
    agg = {}
    for y in range(pd.Timestamp(a.start).year, pd.Timestamp(a.end).year + 1):
        idx = eq.index[eq.index.year == y]
        if len(idx) == 0:
            continue
        prev = eq.index[eq.index < idx[0]]
        e0 = eq.loc[prev[-1]] if len(prev) else eq.loc[idx[0]]
        e1 = eq.loc[idx[-1]]
        yr_ret = (e1 / e0 - 1) * 100
        eq_y = eq.loc[:idx[-1]]
        mdd = (eq_y / eq_y.cummax() - 1).min() * 100
        ann = ((1 + yr_ret / 100) ** (252 / len(idx)) - 1) * 100
        calmar = abs(ann / mdd) if mdd else 0

        w_prev = hold.shift(1).loc[idx].fillna(0.0)
        raw = (w_prev * ret.loc[idx]).fillna(0.0)
        contrib = raw * 100
        cash_w = (1 - hold.loc[idx].sum(axis=1)).clip(lower=0)
        cash_pt = (cash_w.shift(1).fillna(0) * cash_d).sum() * 100
        gross = contrib.sum().sum() + cash_pt
        dis = sum(1 for mo in pd.period_range(idx[0], idx[-1], freq='M')
                  if g._gap_at(GAP, mo.strftime('%Y-%m'))[0] > cfg['gap_line'])
        eq_prev = eq.shift(1).fillna(eq.iloc[0]).loc[idx]
        for c, v in (raw.mul(eq_prev, axis=0)).sum().items():
            agg[c] = agg.get(c, 0.0) + v
        cash_yuan = (cash_w.shift(1).fillna(0) * cash_d * eq_prev).sum()
        agg['__cash__'] = agg.get('__cash__', 0.0) + cash_yuan
        detail[str(y)] = dict(ret=round(yr_ret, 2), mdd=round(mdd, 2), calmar=round(calmar, 2),
                              trades=int((tr['y'] == y).sum()),
                              exposure=round(hold.loc[idx].sum(axis=1).mean() * 100, 1),
                              contrib={c: round(v, 2) for c, v in contrib.sum().items() if abs(v) > 0.005},
                              cash=round(cash_pt, 2), resid=round(yr_ret - gross, 2),
                              disaster_months=dis)

    total = (eq.iloc[-1] / eq.iloc[0] - 1) * 100
    if a.json:
        print(json.dumps(dict(total=round(total, 2), years=detail), ensure_ascii=False, indent=1))
        return 0

    print('逐年贡献  %s → %s  累计 %+.2f%%  笔数 %d  最大回撤 %.2f%%  Calmar %.2f'
          % (a.start, a.end, total, r['trades'], r['mdd'], r['calmar']))
    tot_log = np.log(1 + total / 100)
    print('\n%-6s%8s%8s%8s%6s%10s%8s%10s' % ('年', '收益', '回撤', 'Calmar', '笔数', '平均暴露', '灾档月', '贡献占比'))
    for y, d in detail.items():
        share = np.log(1 + d['ret'] / 100) / tot_log * 100
        print('%-6s%7.2f%%%7.2f%%%8.2f%6d%9.1f%%%8d%9.1f%%'
              % (y, d['ret'], d['mdd'], d['calmar'], d['trades'], d['exposure'], d['disaster_months'], share))
    eq0 = eq.iloc[0]
    print('\n七年汇总（pt，按起始本金折算，可跨年相加）')
    sc = {k: v / eq0 * 100 for k, v in agg.items() if k != '__cash__'}
    for c, v in sorted(sc.items(), key=lambda x: -x[1]):
        print('  %-28s %+7.2f' % ('%s %s' % (c, NAMES.get(c, '')), v))
    print('  %-28s %+7.2f' % ('现金', agg.get('__cash__', 0) / eq0 * 100))
    resid7 = total - sum(sc.values()) - agg.get('__cash__', 0) / eq0 * 100
    print('  %-28s %+7.2f' % ('残差（摩擦/漂移/时点）', resid7))
    go = sc.get('000217', 0) + sc.get('006476', 0)
    print('  黄金+原油合计 %+.2f（占累计 %.0f%%），其余八个合计 %+.2f'
          % (go, go / total * 100, sum(sc.values()) - go))
    print('\n分年贡献明细（pt；标的 + 现金 + 残差 = 当年收益）')
    for y, d in detail.items():
        items = sorted(d['contrib'].items(), key=lambda x: -abs(x[1]))
        body = '、'.join('%s %s%+.2f' % (c, NAMES.get(c, ''), v) for c, v in items if abs(v) >= 0.05)
        print('  %s  %s ｜ 现金 %+.2f ｜ 残差 %+.2f ＝ %+.2f' % (y, body or '—', d['cash'], d['resid'], d['ret']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
