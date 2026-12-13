# -*- coding: utf-8 -*-
"""V2.0 回归断言：把关键数字写成检查项，规则/数据一动就会报错。

用法：
    python engine/assert_v20.py                  # 同月 gap 口径（默认，复现已发布数字）
    python engine/assert_v20.py --no-lookahead   # 滞后 1 月 gap 口径（去前视，可实现口径）
    python engine/assert_v20.py --tol 0.1        # 放宽容差

判定逻辑：
  1) 五个区间的累计收益、最大回撤、Calmar 与基准一致（容差 tol，默认 0.05）；
  2) 笔数与出场次数必须完全相同（离散量，不能有容差）；
  3) 当期快照：档位、持仓、现金、所用 gap 月份。

注意：基准是「公开累计净值」口径。README 第 3 节的 +41.40/−5.85/0.91/299 是
「复权净值」口径，那份数据不在仓库里，所以本脚本不校那四条，只校本仓可复现的链路。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import growth_v20 as g

EXP = os.path.join(g.ROOT, 'expected_public.json')
LAG1 = os.path.join(g.ROOT, 'data', 'gap_lag1.csv')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tol', type=float, default=0.05, help='百分比指标容差（百分点）')
    ap.add_argument('--data-dir', default=None)
    ap.add_argument('--no-lookahead', action='store_true', help='改用滞后 1 月的 gap 口径')
    a = ap.parse_args()

    exp = json.load(open(EXP, encoding='utf-8'))
    gap_file = LAG1 if a.no_lookahead else None
    wins = exp['windows_no_lookahead'] if a.no_lookahead else exp['windows']
    cur = exp['current_no_lookahead'] if a.no_lookahead else exp['current']
    cfg = dict(g.BASE, same_day=True)
    fails = []

    print('口径：%s' % ('滞后 1 月 gap（去前视）' if a.no_lookahead else '同月 gap'))
    for w, (s0, e0) in g.WINS.items():
        r = g.run(s0, e0, cfg, data_dir=a.data_dir, gap_file=gap_file)
        e = wins[w]
        for k in ('tot', 'mdd', 'calmar'):
            if abs(r[k] - e[k]) > a.tol:
                fails.append('%s %s: 实得 %.2f ≠ 基准 %.2f' % (w, k, r[k], e[k]))
        for k in ('trades', 'exits'):
            if r[k] != e[k]:
                fails.append('%s %s: 实得 %d ≠ 基准 %d' % (w, k, r[k], e[k]))
        print('%s  实得 %+.2f/%+.2f/%.2f/%d笔 ｜ 基准 %+.2f/%+.2f/%.2f/%d笔'
              % (w, r['tot'], r['mdd'], r['calmar'], r['trades'],
                 e['tot'], e['mdd'], e['calmar'], e['trades']))

    st = g.current(cfg, data_dir=a.data_dir, gap_file=gap_file)
    if st['cap_pct'] != cur['cap_pct']:
        fails.append('当期档位 %.1f%% ≠ 基准 %.1f%%' % (st['cap_pct'], cur['cap_pct']))
    if list(st['hold']) != list(cur['hold']):
        fails.append('当期持仓应含 %s，实得 %s' % (list(cur['hold']), list(st['hold'])))
    if abs(st['cash'] - cur['cash']) > 0.5:
        fails.append('当期现金 %.1f%% ≠ 基准 %.1f%%' % (st['cash'], cur['cash']))
    if st.get('gap_month') != cur.get('gap_month'):
        fails.append('当期 gap 月份 %s ≠ 基准 %s' % (st.get('gap_month'), cur.get('gap_month')))
    print('当期 %s  档位 %.1f%%  YTD %+.2f%%  持仓 %s  现金 %.1f%%  gap %.4f(%s)'
          % (st['asof'], st['cap_pct'], st['ytd'], st['hold'], st['cash'],
             st['gap'], st.get('gap_month')))

    if fails:
        print('\n失败 %d 项：' % len(fails))
        for x in fails:
            print('  - ' + x)
        return 1
    print('\n结果：全部通过（容差 ±%.2f 百分点，笔数严格相等）' % a.tol)
    return 0


if __name__ == '__main__':
    sys.exit(main())
