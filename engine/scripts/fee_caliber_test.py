# -*- coding: utf-8 -*-
"""费用口径 × 现金计息 四格对照（2026-12-15）

回答：回测里「每次成交 0.2%」的假设，与场外真实赎回费（<7 天 1.5%、≥7 天 0、FIFO）
差多少；以及空仓那部分钱按 1.3%（货基）还是 1.8%（活期+ + 短债两层）计息，影响多少。

用法：
    python engine/scripts/fee_caliber_test.py
    python engine/scripts/fee_caliber_test.py --gap engine/data/gap_lag1.csv

结论见 docs/fee_caliber.md：
    公开链七年 flat +31.87% → real +29.20%（−2.67pt），Calmar 0.72 → 0.61；
    现金 1.3% → 1.8% 四格都 +2.2~2.4pt。两者可叠加。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import growth_v20 as g  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gap', default=None, help='gap.csv 路径（默认 engine/data/gap.csv）')
    a = ap.parse_args()
    print('| 费用口径 | 现金计息 | 七年累计 | 回撤 | Calmar | 2026 | 2026 回撤 | 2026 Calmar | 笔数 |')
    print('|---|---|---|---|---|---|---|---|---|')
    for fee, tag in [({}, 'flat 0.2%'), ({'fee_mode': 'real'}, 'real 阶梯+FIFO')]:
        for cr in (0.013, 0.018):
            cfg = dict(g.BASE, same_day=True, cash_rate=cr, **fee)
            r7 = g.run(*g.WINS['2020-26'], cfg, gap_file=a.gap)
            r26 = g.run(*g.WINS['2026'], cfg, gap_file=a.gap)
            print('| %s | %.1f%% | %+.2f%% | %.2f%% | %.2f | %+.2f%% | %.2f%% | %.2f | %d |'
                  % (tag, cr * 100, r7['tot'], r7['mdd'], r7['calmar'],
                     r26['tot'], r26['mdd'], r26['calmar'], r7['trades']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
