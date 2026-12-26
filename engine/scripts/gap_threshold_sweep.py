# -*- coding: utf-8 -*-
"""gap 档位阈值（默认 1.8）一维扇描 —— 检验「旋钮是平台还是尖峰」

用法：
    python engine/scripts/gap_threshold_sweep.py
    python engine/scripts/gap_threshold_sweep.py --gap engine/data/gap_lag1.csv
    python engine/scripts/gap_threshold_sweep.py --nav engine/data/pool_nav_reinv.csv   # 复权主表口径
前提：默认走公开累计净值链，先跑一次 engine/scripts/build_nav.py 生成 engine/data/pool_nav.csv；
--nav 指定的池子（如已入库的复权池）不需要 build_nav。

口径：同 README —— 14:30 决策、15:00 前提交、当日净值成交（same_day=True），
无噪声、无刀口缓冲、窗口 2020-01-02 ~ 2026-12-02。
输出：终端 markdown 表 + engine/expected_gap_sweep.json
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import growth_v20 as g  # noqa: E402

LINES = [round(1.50 + 0.05 * i, 2) for i in range(15)]
W0, W1 = g.WINS['2020-26']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gap', default=None, help='gap.csv 路径，默认 engine/data/gap.csv')
    ap.add_argument('--nav', default=None,
                    help='净值池路径；默认 engine/data/pool_nav.csv（公开链），复权主表口径传 engine/data/pool_nav_reinv.csv')
    ap.add_argument('--out', default=os.path.join(g.ROOT, 'expected_gap_sweep.json'))
    a = ap.parse_args()

    *_, gap = g.load(gap_file=a.gap, nav_file=a.nav)
    rows = []
    for line in LINES:
        r = g.run(W0, W1, dict(g.BASE, same_day=True, gap_line=line), gap_file=a.gap, nav_file=a.nav)
        rows.append(dict(
            line=line, tot=r['tot'], mdd=r['mdd'], calmar=r['calmar'],
            sharpe=r['sharpe'], trades=r['trades'],
            doom_months=sum(1 for v in gap.values() if v > line),
            near_months=sum(1 for v in gap.values() if abs(v - line) < 0.15),
        ))
        print(f"line={line:.2f}  {r['tot']:+.2f}%  mdd {r['mdd']:.2f}%  "
              f"Calmar {r['calmar']:.2f}  {r['trades']} 笔", flush=True)

    json.dump(rows, open(a.out, 'w'), ensure_ascii=False, indent=1)

    print()
    print('| gap阈值 | 累计 | 最大回撤 | Calmar | 笔数 | 灾档月数 | 距阈值<0.15 月数 |')
    print('|---|---|---|---|---|---|---|')
    for x in rows:
        print(f"| {x['line']:.2f} | {x['tot']:+.2f}% | {x['mdd']:.2f}% | {x['calmar']:.2f} | "
              f"{x['trades']} | {x['doom_months']} | {x['near_months']} |")


if __name__ == '__main__':
    main()
