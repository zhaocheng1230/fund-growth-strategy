# -*- coding: utf-8 -*-
"""从天天基金公开接口生成 engine/data/pool_nav.csv（累计净值，按各自首个净值归一到 1.0）。

数据源：https://fund.eastmoney.com/pingzhongdata/<code>.js
字段：Data_ACWorthTrend = [[毫秒时间戳, 累计净值], ...]
只用公开数据，不含任何个人持仓信息。

用法：python engine/scripts/build_nav.py [--out engine/data/pool_nav.csv]
"""
import argparse
import json
import os
import re
import time
import urllib.request

import pandas as pd

POOL = ['005658', '005919', '007301', '001595', '012644',
        '012349', '018044', '000217', '006476', '007195']
URL = 'https://fund.eastmoney.com/pingzhongdata/{code}.js'
UA = {'User-Agent': 'Mozilla/5.0'}


def fetch(code):
    req = urllib.request.Request(URL.format(code=code), headers=UA)
    txt = urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'ignore')
    m = re.search(r'Data_ACWorthTrend\s*=\s*(\[\[.*?\]\])', txt)
    if not m:
        raise RuntimeError('%s 未取到 Data_ACWorthTrend' % code)
    rows = json.loads(m.group(1))
    # 天天基金的毫秒时间戳是北京时间 0 点；按 UTC 解析会整体早一天（周日日期）
    s = pd.Series({pd.Timestamp(ts, unit='ms', tz='UTC').tz_convert('Asia/Shanghai').normalize().tz_localize(None): v
                   for ts, v in rows}).sort_index()
    s = s[~s.index.duplicated(keep='last')]
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'data', 'pool_nav.csv'))
    a = ap.parse_args()
    cols = []
    for c in POOL:
        s = fetch(c)
        cols.append(s.rename(c))
        print('%s  %s → %s  %d 条' % (c, s.index.min().date(), s.index.max().date(), len(s)))
        time.sleep(1)
    nav = pd.concat(cols, axis=1, sort=True).sort_index()
    nav = nav / nav.apply(lambda col: col.dropna().iloc[0])
    nav.index.name = 'date'
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    nav.round(6).to_csv(a.out, float_format='%.6f')
    print('写出 %s  形状 %s  末行 %s' % (a.out, nav.shape, nav.index[-1].date()))


if __name__ == '__main__':
    main()
