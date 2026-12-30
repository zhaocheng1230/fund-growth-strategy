#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取 9 个锚的日收盘历史 → engine/data/anchors/*.csv。

数据源：腾讯行情（指数/ETF/恒生科技）、新浪全球期货（纳指期货/布伦特原油）。
512480（半导体ETF）按 2021-03-29、2026-07-03 两次份额拆分手工复权。
"""
import os
import re
import json
import time
import urllib.request
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'anchors')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'

TENCENT = {
    '000300': ('sh000300', 'kline'),
    '000905': ('sh000905', 'kline'),
    '399986': ('sz399986', 'kline'),
    '000922': ('sh000922', 'kline'),
    '518880': ('sh518880', 'kline'),
    '512480': ('sh512480', 'kline'),
    'HSTECH': ('hkHSTECH', 'hkfq'),
}
SINA = {'NQ': 'NQ', 'OIL': 'OIL'}


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA,
                                               'Referer': 'https://finance.sina.com.cn'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', 'ignore')


def fetch_tencent(code, kind):
    if kind == 'kline':
        url = f'https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param={code},day,,,2000'
    else:
        url = f'https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get?param={code},day,,,2000,qfq'
    j = json.loads(_get(url))
    d = j['data'][code]
    rows = d.get('day') or d.get('qfqday') or []
    out = [(x[0], float(x[2])) for x in rows if len(x) >= 3]
    return pd.DataFrame(out, columns=['date', 'close']).set_index('date')


def fetch_sina(symbol):
    url = ('https://stock2.finance.sina.com.cn/futures/api/jsonp.php/'
           f'var%20_x=/GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={symbol}')
    txt = _get(url)
    m = re.search(r'var _x=\((.*)\)\s*;?\s*$', txt, re.S)
    if not m:
        m = re.search(r'\[(.*)\]', txt, re.S)
        raw = '[' + m.group(1) + ']' if m else '[]'
    else:
        raw = m.group(1)
    rows = json.loads(raw)
    out = [(x['date'], float(x['close'])) for x in rows]
    return pd.DataFrame(out, columns=['date', 'close']).set_index('date')


def adjust_512480(df):
    """两次 1:2 份额拆分：2019-06-12~2021-03-26 ×0.25，2021-03-29~2026-07-02 ×0.5。"""
    df = df.copy()
    idx = pd.to_datetime(df.index)
    f = pd.Series(1.0, index=idx)
    f[idx < pd.Timestamp('2021-03-29')] = 0.25
    f[(idx >= pd.Timestamp('2021-03-29')) & (idx < pd.Timestamp('2026-07-03'))] = 0.5
    df['close'] = df['close'].values * f.values
    return df


def main():
    os.makedirs(OUT, exist_ok=True)
    for key, (code, kind) in TENCENT.items():
        df = fetch_tencent(code, kind)
        out_key = key
        if key == '512480':
            df = adjust_512480(df)
            out_key = '512480_adj'
        df.to_csv(os.path.join(OUT, f'{out_key}.csv'))
        print(f'{out_key}: {len(df)} rows, {df.index.min()} ~ {df.index.max()}')
        time.sleep(0.2)
    for key, sym in SINA.items():
        df = fetch_sina(sym)
        df.to_csv(os.path.join(OUT, f'{key}.csv'))
        print(f'{key}: {len(df)} rows, {df.index.min()} ~ {df.index.max()}')
        time.sleep(0.2)


if __name__ == '__main__':
    main()
