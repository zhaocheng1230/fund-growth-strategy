# -*- coding: utf-8 -*-
"""从 FRED 公开接口重算 gap 月度序列（gap.csv 的唯一生成方式）。

公式（由 gap.csv 的 143 个月逐位反推确认，最大绝对误差 1.2e-4，即四位小数的舍入级）：

    gap = 5.0 + 1.5 x 核心PCE同比 - 失业率 - 联邦基金有效利率

    核心PCE同比 = PCEPILFE 原始指数（季调，Index 2017=100）自算的 12 个月变动率（%）
                  （不取四舍五入后的同比值；2015-06 自算 1.2542% ↔ FRED pc1 1.25415%，一致）
    失业率      = UNRATE（%）
    有效利率    = FEDFUNDS（%，月均有效联邦基金利率）

注意与 README 的两处措辞差别（按实际复现结果写）：
  1. 通胀项用的是**核心** PCE（PCEPILFE），不是总体 PCE（PCEPI）。
  2. 利率项用的是 **FEDFUNDS 有效利率**，不是目标区间上下限的中值；
     用目标区间中值复现时最大误差 0.56，档位会翻转 20 个月。

前视说明：已发布的 gap.csv 用的是「同月」宏观值，但同月核心 PCE 在次月末才公布、
同月失业率在次月首周公布、同月有效利率在次月首日公布 → 同月口径含约 1 个月前视。
对月末交易日而言，滞后 1 个月（--lag 1）的口径才是当时真正拿得到的数。

缺失处理：任一分量缺失时，该分量沿用最近一个已公布的值（分量级 carry-forward），
并在 stderr 打印提示；整月三个分量都无值才输出 NaN（不写进 CSV）。

快照说明：`engine/data/gap.csv` 是 2026-12-13 的 FRED 抓取快照（143 个月，2015-01~2026-11），
此后未再重新生成。FRED 会回改历史值（PCE 初值/终值、失业率修订），`--check` 若出现差异先当修订看、
不是公式错；回测归档以仓库这份快照为准。2026-12-26 用当日 FRED 逐月复核：2015-01~2026-06 逐位一致，
2026-07~2026-11 共 5 个月有修订差（最大 +0.2279，2026-09 由 1.7636→1.8204 翻为灾档）。
注意 `--check` 只比 csv 里的月份（gap.csv 到 2026-11）；回测窗口里的 2026-12 由引擎沿用
11 月整月 gap（不在 csv 内），所以不计入 diff 月份清单。

用法：
    python engine/scripts/build_gap.py --check                 # 复现并校验现有 gap.csv
    python engine/scripts/build_gap.py --out engine/data/gap.csv
    python engine/scripts/build_gap.py --lag 1 --out engine/data/gap_lag1.csv
"""
import argparse
import io
import os
import sys
import urllib.request

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, 'data', 'gap.csv')
FRED = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}'
SERIES = ('PCEPILFE', 'UNRATE', 'FEDFUNDS')
START = '2015-01'
LINE = 1.8


def fetch(sid):
    """抓 FRED CSV（不改 UA，FRED 会拒自定义 UA）。"""
    url = FRED.format(sid=sid)
    req = urllib.request.Request(url, headers={'Accept-Encoding': 'identity'})
    raw = urllib.request.urlopen(req, timeout=60).read().decode('utf-8')
    df = pd.read_csv(io.StringIO(raw))
    df.columns = ['date', 'value']
    df['value'] = pd.to_numeric(df['value'], errors='coerce')
    s = pd.Series(df['value'].values,
                  index=pd.PeriodIndex(pd.to_datetime(df['date']), freq='M')).astype(float)
    return s[~s.index.duplicated(keep='last')].sort_index()


def build(lag=0, verbose=True):
    """算 gap 序列。lag=0 同月口径（复现已发布 gap.csv）；lag=1 去前视口径。"""
    core, unrate, effr = (fetch(s) for s in SERIES)
    pce_yoy = core.pct_change(12) * 100
    end = max(core.dropna().index.max(), unrate.dropna().index.max(),
              effr.dropna().index.max())
    idx = pd.period_range(START, end, freq='M')
    rows, missing = [], []
    for m in idx:
        parts = []
        for series, name in ((pce_yoy, 'PCEPILFE'), (unrate, 'UNRATE'), (effr, 'FEDFUNDS')):
            src = m - lag
            v = series.get(src, float('nan'))
            if pd.isna(v):
                past = series[series.index <= src].dropna()
                if len(past):
                    v = past.iloc[-1]
                    if verbose:
                        print('[warn] %s 分量缺失（%s），沿用 %s = %.4f'
                              % (m, name, past.index[-1], v), file=sys.stderr)
                else:
                    missing.append((m, name))
                    parts.append(float('nan'))
                    continue
            parts.append(float(v))
        p, u, f = parts
        rows.append(dict(month=str(m), gap=5.0 + 1.5 * p - u - f))
    df = pd.DataFrame(rows).set_index('month')['gap']
    df = df[~df.index.isin([str(m) for m, _ in missing])]
    return df, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=DEFAULT_OUT)
    ap.add_argument('--lag', type=int, default=0, help='分量滞后月数，0=同月口径（复现 gap.csv）')
    ap.add_argument('--check', action='store_true', help='只校验，不写文件')
    a = ap.parse_args()
    df, missing = build(a.lag)
    print('算出 %d 个月：%s ~ %s' % (len(df), df.index[0], df.index[-1]))
    if a.check:
        path = os.path.join(ROOT, 'data', 'gap.csv')
        old = pd.read_csv(path, dtype={'month': str}).set_index('month')['gap']
        common = [m for m in df.index if m in old.index]
        diff = (df.loc[common] - old.loc[common]).abs()
        print('与现有 gap.csv 重叠 %d 个月：最大误差 %.2e，平均 %.2e'
              % (len(common), diff.max(), diff.mean()))
        miss_old = [m for m in old.index if m not in df.index]
        new_m = [m for m in df.index if m not in old.index]
        print('现有文件有、新算没有：%s' % (miss_old or '无'))
        print('新算有、现有文件没有：%s' % (new_m or '无'))
        if diff.max() > 0.01:
            print('差异 >0.01：先查是不是 FRED 修订了历史值（PCE 初值/终值、失业率），不是公式错；'
                  '回测归档以仓库快照（2026-12-13 抓取）为准。')
        return
    df.round(4).to_csv(a.out, float_format='%.4f', header=['gap'])
    print('写出 %s' % a.out)


if __name__ == '__main__':
    main()
