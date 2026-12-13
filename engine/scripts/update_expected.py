# -*- coding: utf-8 -*-
"""重生成 engine/expected_public.json（回归基准）。

警告：这是「刷新基准」，不是「校验」。校验请跑 engine/assert_v20.py。
基准数字全部来自引擎实跑，不手写，避免抄错。

两套 gap 口径都写进基准：
  windows             同月 gap（engine/data/gap.csv）→ 复现已发布的数字，含约 1 个月宏观前视
  windows_no_lookahead 滞后 1 月 gap（engine/data/gap_lag1.csv）→ 去前视，真实可实现口径

用法：python engine/scripts/update_expected.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'engine'))
import growth_v20 as g

KEYS = ('tot', 'ann', 'mdd', 'calmar', 'sharpe', 'trades', 'exits')
CKEYS = ('asof', 'cap_pct', 'gap', 'gap_month', 'ytd', 'mdd', 'calmar', 'trades', 'hold', 'cash')


def snap(gap_file):
    cfg = dict(g.BASE, same_day=True)
    wins = {}
    for w, (s0, e0) in g.WINS.items():
        r = g.run(s0, e0, cfg, gap_file=gap_file)
        wins[w] = {k: r[k] for k in KEYS}
    st = g.current(cfg, gap_file=gap_file)
    return wins, {k: st[k] for k in CKEYS}


def main():
    data = os.path.join(ROOT, 'engine', 'data')
    w1, c1 = snap(os.path.join(data, 'gap.csv'))
    w2, c2 = snap(os.path.join(data, 'gap_lag1.csv'))
    out = dict(
        口径='公开累计净值（天天基金 Data_ACWorthTrend），同日成交',
        数据末端=c1['asof'],
        说明=('windows = 同月 gap（含约 1 个月宏观前视，仅用于复现已发布数字）；'
             'windows_no_lookahead = 滞后 1 月 gap（去前视，真实可实现口径）。'
             '两套口径的 gap 文件都在 engine/data/ 下，可直接用 --gap 复跑。'),
        windows=w1,
        windows_no_lookahead=w2,
        current=c1,
        current_no_lookahead=c2)
    path = os.path.join(ROOT, 'engine', 'expected_public.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('写出 %s' % path)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
