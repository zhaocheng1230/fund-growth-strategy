# -*- coding: utf-8 -*-
"""跨起点稳健性：同一套规则换起点重跑，看结论是不是只在某一段行情成立。

与 WINS（同一段回测的子区间）不同：这里每个起点都是从头建仓、独立走完到同一天。
池子受基金成立时间限制，可选起点有限（见 --start 参数）。

用法：python engine/cross_start.py
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import growth_v20 as g

STARTS = [('2019-09-01', '2026-12-02'), ('2020-01-02', '2026-12-02'),
          ('2021-01-04', '2026-12-02'), ('2022-03-01', '2026-12-02')]
END = '2026-12-02'


def main():
    P = pd.read_csv(os.path.join(g.ROOT, 'data', 'pool_nav.csv'), index_col=0,
                   parse_dates=True).sort_index().ffill()
    print('%-12s %-6s %9s %9s %8s %8s %8s %7s' % ('起点', '口径', '年化', '最大回撤',
          'Calmar', '夏普', '累计', '笔数'))
    rows = []
    for sd in (True, False):
        tag = '同日' if sd else '次日'
        cfg = dict(g.BASE, same_day=sd)
        for s0, e0 in STARTS:
            avail = sum(1 for c in P.columns if P[c].dropna().index.min() <= pd.Timestamp(s0))
            r = g.run(s0, e0, cfg)
            rows.append((s0, tag, r, avail))
            print('%-12s %-6s %+8.2f%% %+8.2f%% %8.2f %8.2f %+7.2f%% %7d  (可选 %d 只)' % (
                s0, tag, r['ann'], r['mdd'], r['calmar'], r['sharpe'], r['tot'], r['trades'], avail))
    print()
    for sd in (True, False):
        tag = '同日' if sd else '次日'
        rs = [x for x in rows if x[1] == tag]
        print('%s口径：年化 %s ｜ 回撤 %s ｜ Calmar %s' % (
            tag,
            ' '.join('%+.2f' % x[2]['ann'] for x in rs),
            ' '.join('%+.2f' % x[2]['mdd'] for x in rs),
            ' '.join('%.2f' % x[2]['calmar'] for x in rs)))


if __name__ == '__main__':
    main()
