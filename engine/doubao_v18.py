# -*- coding: utf-8 -*-
"""豆包 V1.8 规则独立复现（clean room，外部评审用）。

规则照抄 V1.8：
  - 每月最后一个交易日调仓，筛选三条件（61 日动量>0、现价>MA60、偏离 MA60<25%），
    按「动量÷20 日年化波动」打分取前 5，按 1/60 日波动归一，单只≤25%、同簇≤35%；
  - 权益敞口由 gap 档位决定：gap>1.8 → 30%，否则 80%；
  - 日检出场：跌破 MA60 卖出、自峰值回撤 −12% 止损；
  - 调仓死区 5%、单笔摩擦 0.2%、现金 1.3%/年。

与 V2.0 引擎的差别：V2.0 的信号在月末交易日当天成交，本脚本默认「信号日定信号、次日净值成交」，
--same-day 可切回同日成交（带前视，仅作对照）。

口径说明：gap 用的是本仓库 engine/data/gap.csv（V2.0 实现口径：核心 PCE + FEDFUNDS）。
V1.8 档案的原始口径是「总体 PCE + 目标区间中值」，用那套口径复现的结果是同日 +42.55% / 次日 +31.64%，
换成仓库口径后是同日 +37.93% / 次日 +24.95%。差异来自宏观序列口径与 2025-10 缺月的补法，不是规则差异。

数据全部取自本仓库已有文件，不额外下载：
  engine/data/pool_nav.csv  10 只基金公开累计净值（build_nav.py 生成）
  engine/data/gap.csv        gap 月度序列（build_gap.py 生成）
gap 缺失月沿用最近一个已公布月份，与 growth_v20.py 的取数规则一致。

用法：python engine/doubao_v18.py [--same-day] [--start YYYY-MM-DD] [--end YYYY-MM-DD]
"""
import json
import math
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'engine', 'data')

POOL = [
    ('005658', '华夏沪深300ETF联接C', 'A股宽基'),
    ('005919', '天弘中证500ETF联接C', 'A股宽基'),
    ('007301', '国联安中证半导体ETF联接C', 'A股科技'),
    ('001595', '天弘中证银行ETF联接C', 'A股金融'),
    ('012644', '招商中证红利ETF联接C', 'A股红利'),
    ('012349', '天弘恒生科技ETF联接C', '港股科技'),
    ('018044', '天弘纳斯达克100C', '海外QDII'),
    ('000217', '华安黄金ETF联接C', '黄金'),
    ('006476', '南方原油C', '原油'),
    ('007195', '长城短债C', '债券'),
]

PARAMS = dict(top_n=5, ma=60, mom=61, dev_max=0.25, single_max=0.25, cluster_max=0.35,
              band=0.05, stop=0.12, exposure_ok=0.80, exposure_bad=0.30, gap_th=1.8,
              fee=0.002, cash_rate=0.013, rank_vol=20, weight_vol=60)
START, END = '2020-01-02', '2026-12-02'


def load_prices():
    df = pd.read_csv(os.path.join(DATA, 'pool_nav.csv'), index_col=0, parse_dates=True)
    df = df.sort_index().ffill()
    out = {}
    for code, name, _cl in POOL:
        s = df[code].dropna()
        out[code] = (name, [d.strftime('%Y-%m-%d') for d in s.index], list(s.values))
    return out


def load_gap():
    g = pd.read_csv(os.path.join(DATA, 'gap.csv'), dtype={'month': str})
    gap = dict(zip(g.month, g.gap))
    months = sorted(gap)

    def at(d):
        m = d[:7]
        if m in gap:
            return gap[m], m
        prev = [x for x in months if x <= m]
        if prev:
            return gap[prev[-1]], prev[-1]
        return 1.9, None

    return at


class F:
    """单只基金的净值序列（价格已归一，比值类指标与原始累计净值等价）。"""

    def __init__(self, code, name, dates, px):
        self.code, self.name = code, name
        self.dates, self.px = dates, px
        self.idx = dict((d, i) for i, d in enumerate(dates))

    def at(self, d):
        i = self.idx.get(d)
        return None if i is None else self.px[i]

    def upto(self, d):
        i = self.idx.get(d)
        if i is None:
            ks = [k for k in self.idx if k <= d]
            i = self.idx[max(ks)] if ks else None
        return None if i is None else self.px[i]

    def ma(self, d, n):
        i = self.idx.get(d)
        if i is None:
            return None
        j = max(0, i - n + 1)
        seg = self.px[j:i + 1]
        return sum(seg) / len(seg) if seg else None

    def ago(self, d, n):
        i = self.idx.get(d)
        if i is None or i - n < 0:
            return None
        return self.px[i - n]

    def vol(self, d, n):
        i = self.idx.get(d)
        if i is None or i < n:
            return None
        seg = self.px[i - n:i + 1]
        rs = [seg[k] / seg[k - 1] - 1 for k in range(1, len(seg))]
        mu = sum(rs) / len(rs)
        sd = math.sqrt(sum((r - mu) ** 2 for r in rs) / (len(rs) - 1))
        return sd * math.sqrt(252)


def run(same_day=False, start=START, end=END):
    prices = load_prices()
    gap_at = load_gap()
    P = PARAMS
    funds = dict((c, F(c, n, prices[c][1], prices[c][2])) for c, n, _g in POOL)
    cluster = dict((c, g) for c, _n, g in POOL)
    cal = set()
    for f in funds.values():
        cal.update(f.dates)
    dates = sorted(d for d in cal if start <= d <= end)
    cash = 100000.0
    pos = {}
    pending = []
    trades, eq = [], []
    cash_rate_d = P['cash_rate'] / 244.0

    def do_trade(d, c, side, amt, tag):
        nonlocal cash
        f = funds[c]
        px = f.at(d)
        if not px:
            return
        if side == 'buy':
            fee = amt * P['fee']
            cash -= amt + fee
            p = pos.setdefault(c, {'sh': 0.0, 'peak': 0.0, 'last_px': px})
            p['sh'] += amt / px
            p['peak'] = max(p['peak'], px)
            trades.append({'date': d, 'side': 'buy', 'code': c, 'name': f.name,
                           'px': round(px, 6), 'amount': round(amt, 2), 'tag': tag})
        else:
            p = pos.get(c)
            if not p or p['sh'] <= 0:
                return
            sh = min(p['sh'], amt / px)
            gross = sh * px
            cash += gross - gross * P['fee']
            p['sh'] -= sh
            if p['sh'] <= 1e-9:
                pos.pop(c, None)
            trades.append({'date': d, 'side': 'sell', 'code': c, 'name': f.name,
                           'px': round(px, 6), 'amount': round(gross, 2), 'tag': tag})

    def value(d):
        v = cash
        for c, p in pos.items():
            px = funds[c].upto(d) or p['last_px']
            p['last_px'] = px
            v += p['sh'] * px
        return v

    def month_end(d):
        i = dates.index(d)
        return i + 1 >= len(dates) or dates[i + 1][:7] != d[:7]

    def targets(d):
        g, _gm = gap_at(d)
        expo = P['exposure_bad'] if g > P['gap_th'] else P['exposure_ok']
        cands = []
        for c, _n, _g2 in POOL:
            f = funds[c]
            px = f.at(d)
            ma = f.ma(d, P['ma'])
            m0 = f.ago(d, P['mom'])
            if not px or not ma or not m0 or m0 <= 0:
                continue
            if px <= ma or abs(px / ma - 1) >= P['dev_max'] or px / m0 - 1 <= 0:
                continue
            vv = f.vol(d, P['rank_vol'])
            if not vv or vv <= 0:
                continue
            cands.append(((px / m0 - 1) / vv, c, px))
        cands.sort(key=lambda t: -t[0])
        top = cands[:P['top_n']]
        if not top:
            return {}, expo
        raw = {}
        for _sc, c, _px in top:
            v60 = funds[c].vol(d, P['weight_vol'])
            raw[c] = 1.0 / (v60 if v60 and v60 > 0 else 0.15)
        tot = sum(raw.values())
        w = dict((c, v / tot * expo) for c, v in raw.items())
        for _ in range(6):
            for c in list(w):
                if w[c] > P['single_max'] + 1e-9:
                    w[c] = P['single_max']
            used = {}
            for c in sorted(w, key=lambda k: -w[k]):
                cl = cluster[c]
                used.setdefault(cl, 0.0)
                if used[cl] > P['cluster_max'] + 1e-9:
                    w[c] = 0.0
                else:
                    used[cl] += w[c]
            s = sum(w.values())
            if s <= 0:
                break
            w = dict((c, v * expo / s) for c, v in w.items())
        return w, expo

    for i, d in enumerate(dates):
        cash *= (1 + cash_rate_d)
        for item in list(pending):
            if item[0] != d:
                continue
            pending.remove(item)
            _ed, c, side, amt, tag = item
            do_trade(d, c, side, amt, tag)
        for c in list(pos.keys()):
            f = funds[c]
            px = f.at(d)
            if not px:
                continue
            p = pos[c]
            p['peak'] = max(p['peak'], px)
            ma = f.ma(d, P['ma'])
            nxt_d = dates[i + 1] if i + 1 < len(dates) else d
            if ma and px < ma:
                if same_day:
                    do_trade(d, c, 'sell', p['sh'] * px, '破MA60')
                else:
                    pending.append((nxt_d, c, 'sell', p['sh'] * px, '破MA60'))
                continue
            if p['peak'] > 0 and px <= p['peak'] * (1 - P['stop']):
                if same_day:
                    do_trade(d, c, 'sell', p['sh'] * px, '止损')
                else:
                    pending.append((nxt_d, c, 'sell', p['sh'] * px, '止损'))
        if month_end(d):
            w, expo = targets(d)
            v = value(d)
            nd = d if same_day else (dates[i + 1] if i + 1 < len(dates) else None)
            if nd:
                for c, _n, _g2 in POOL:
                    px = funds[c].upto(d)
                    if not px:
                        continue
                    cur = pos.get(c, {}).get('sh', 0.0) * px / v if v else 0.0
                    tgt = w.get(c, 0.0)
                    if abs(tgt - cur) < P['band']:
                        continue
                    amt = abs(tgt - cur) * v
                    side = 'sell' if tgt < cur else 'buy'
                    if same_day:
                        do_trade(d, c, side, amt, '调仓')
                    else:
                        pending.append((nd, c, side, amt, '调仓'))
        eq.append({'date': d, 'value': value(d)})

    vals = [e['value'] for e in eq]
    peak, mdd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    years = len(dates) / 244.0
    total = vals[-1] / vals[0] - 1
    cagr = (vals[-1] / vals[0]) ** (1 / years) - 1
    rets = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    mu = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))
    yearly = {}
    for y in sorted(set(e['date'][:4] for e in eq)):
        seg = [e['value'] for e in eq if e['date'][:4] == y]
        pk, dd = seg[0], 0.0
        for v in seg:
            pk = max(pk, v)
            dd = min(dd, v / pk - 1)
        yearly[y] = {'ret': round((seg[-1] / seg[0] - 1) * 100, 2), 'mdd': round(dd * 100, 2)}
    return {'total': round(total * 100, 2), 'cagr': round(cagr * 100, 2), 'mdd': round(mdd * 100, 2),
            'calmar': round(cagr / abs(mdd), 2) if mdd < 0 else 0.0,
            'sharpe': round((cagr - P['cash_rate']) / (sd * math.sqrt(252)), 2),
            'trades': len(trades), 'yearly': yearly, 'dates': len(dates)}


def main():
    same = '--same-day' in sys.argv
    start = sys.argv[sys.argv.index('--start') + 1] if '--start' in sys.argv else START
    end = sys.argv[sys.argv.index('--end') + 1] if '--end' in sys.argv else END
    r = run(same_day=same, start=start, end=end)
    tag = '同日成交（带前视，仅作对照）' if same else '次日成交（无前视）'
    print('豆包 V1.8 规则复现：%s  区间 %s ~ %s（%d 个交易日）'
          % (tag, start, end, r['dates']))
    print('累计 %+.2f%%  年化 %+.2f%%  最大回撤 %.2f%%  Calmar %.2f  夏普 %.2f  交易 %d 笔'
          % (r['total'], r['cagr'], r['mdd'], r['calmar'], r['sharpe'], r['trades']))
    for y, v in sorted(r['yearly'].items()):
        print('  %s  %+7.2f%%  回撤 %6.2f%%' % (y, v['ret'], v['mdd']))
    if '--json' in sys.argv:
        p = sys.argv[sys.argv.index('--json') + 1]
        json.dump(r, open(p, 'w'), ensure_ascii=False, indent=1)
        print('saved', p)


if __name__ == '__main__':
    main()
