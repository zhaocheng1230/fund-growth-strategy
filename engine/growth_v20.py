"""V2.0 成长策略引擎（场外基金月频动量轮动 + gap 宏观档位）。

规则唯一真源：改这里就跑这里，不在别处复制参数。
"""
import os
import json
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))

POOL = ['005658', '005919', '007301', '001595', '012644',
        '012349', '018044', '000217', '006476', '007195']

CLUSTER = {
    '005658': 'A股宽基', '005919': 'A股宽基',
    '007301': 'A股科技', '001595': 'A股金融', '012644': 'A股红利',
    '012349': '港股科技', '018044': '海外QDII',
    '000217': '黄金', '006476': '原油', '007195': '债券',
}

# 黄金与原油分属两个簇，同簇 35% 上限管不住两者合并暴露，单独观测/可选限制
PAIR = {'000217', '006476'}

# 场外基金真实赎回费阶梯（持有自然日 → 费率），FIFO 判定持有期
# 数据源：天天基金 f10 基金费率页（jjfl_<code>.html），2026-12-15 抳取
FEE_REAL = {
    '000217': [(7, 0.015), (30, 0.001), (10 ** 9, 0.0)],   # 华安黄金ETF联接C：<7天1.5%，7-30天0.1%
    '006476': [(7, 0.015), (30, 0.005), (10 ** 9, 0.0)],   # 南方原油C：<7天1.5%，7-30天0.5%
}
FEE_REAL_DEFAULT = [(7, 0.015), (10 ** 9, 0.0)]


def _fee_rate(code, days):
    for lim, r in FEE_REAL.get(code, FEE_REAL_DEFAULT):
        if days < lim:
            return r
    return 0.0


def _sell_cash(pos, c, d, sh_q, px, cfg):
    """按 FIFO 逐笔扣赎回费，返回到手现金。fee_mode='real' 时用真实阶梯表，否则按 cfg['fee']。"""
    if cfg.get('fee_mode') != 'real':
        return sh_q * px * (1 - cfg['fee'])
    lots = pos[c].get('lots')
    if not lots:
        return sh_q * px * (1 - cfg['fee'])
    remain, fee_amt, new = sh_q, 0.0, []
    for ld, lsh in lots:
        if remain <= 1e-12:
            new.append([ld, lsh]); continue
        take = min(lsh, remain)
        remain -= take
        fee_amt += take * px * _fee_rate(c, (d - ld).days)
        if lsh - take > 1e-12:
            new.append([ld, lsh - take])
    pos[c]['lots'] = new
    return sh_q * px - fee_amt


BASE = dict(top_n=5, ma=60, dev=0.25, fee=0.002, band=0.05, stop=-0.12,
            cap_lo=0.30, cap_hi=0.80, gap_line=1.8, single=0.25, cluster=0.35,
            eb=0.0, xb=0.0, ec=1, early=0, same_day=False,
            tp_dev=None, tp_mode='exit', cap3=False, gap_mid=0.5, cap_mid=0.55,
            pool=None, sigma_k=0.0, seed=0, cash_rate=0.013, min_hold=0)

WINS = {'2026': ('2026-01-02', '2026-12-02'),
        '2024-26': ('2024-01-02', '2026-12-02'),
        '2022-23': ('2022-01-04', '2023-12-29'),
        '2021-26': ('2021-01-04', '2026-12-02'),
        '2020-26': ('2020-01-02', '2026-12-02')}


def load(data_dir=None, gap_file=None, nav_file=None):
    """读入净值矩阵与 gap 序列，返回 (P, RET, VOL20, VOL60, MOM, GAP)。

    nav_file 缺省 = data_dir/pool_nav.csv（公开累计净值链，build_nav.py 生成）。
    复权主口径（README 第 3 节主表）：nav_file=engine/data/pool_nav_reinv.csv。
    复权池必须带预热段（2013-08 起）——少了前 61 个交易日，开头那个月末的动量算不出来。
    """
    d = data_dir or os.path.join(ROOT, 'data')
    P = pd.read_csv(nav_file or os.path.join(d, 'pool_nav.csv'), index_col=0, parse_dates=True)
    P = P.sort_index().ffill()
    G = pd.read_csv(gap_file or os.path.join(d, 'gap.csv'), dtype={'month': str})
    GAP = {r.month: float(r.gap) for r in G.itertuples()}
    RET = P.pct_change()
    VOL20 = RET.rolling(20).std() * np.sqrt(252)
    VOL60 = RET.rolling(60).std() * np.sqrt(252)
    MOM = P / P.shift(61) - 1
    return P, RET, VOL20, VOL60, MOM, GAP


def _ma(P, d, w, c):
    s = P[c].loc[:d]
    return s.iloc[-w:].mean() if len(s) >= w else np.nan


def _gap_at(GAP, month):
    """取该月 gap。缺失时沿用最近一个已公布月份的 gap。

    早期版本用常数 1.9 兜底，恰好高于 1.8 的灾档线 → 数据缺口会静默变成灾档，
    2025-10 就是这么被错判成 30% 仓位的。这里改成沿用上月，并返回实际使用的月份。
    """
    if month in GAP:
        return GAP[month], month
    prev = [m for m in GAP if m <= month]
    if prev:
        k = max(prev)
        return GAP[k], k
    nxt = [m for m in GAP if m > month]
    if nxt:
        k = min(nxt)
        return GAP[k], k
    return 1.9, None


def _cap(d, cfg, GAP):
    g, _ = _gap_at(GAP, d.strftime('%Y-%m'))
    if cfg['cap3']:
        if g > cfg['gap_line']:
            return cfg['cap_lo']
        if g > cfg['gap_mid']:
            return cfg['cap_mid']
        return cfg['cap_hi']
    return cfg['cap_lo'] if g > cfg['gap_line'] else cfg['cap_hi']


def _signals(d, cfg, P, MOM, VOL20, VOL60, ma, pxs=None):
    mom, p = MOM.loc[d].copy(), P.loc[d].copy()
    if pxs is not None:
        for c, v in pxs.items():
            if not pd.isna(v):
                p[c] = v
    out = {}
    for c in ma:
        m = ma[c]
        if pd.isna(mom[c]) or pd.isna(m) or pd.isna(VOL20.loc[d, c]) or VOL20.loc[d, c] <= 0:
            continue
        if mom[c] > 0 and p[c] > m * (1 + cfg['eb']) and p[c] / m - 1 < cfg['dev']:
            out[c] = (mom[c], mom[c] / VOL20.loc[d, c], VOL60.loc[d, c])
    return out


def _weights(d, cfg, sig, P, GAP):
    if not sig:
        return {}
    rank = sorted(sig, key=lambda c: -sig[c][1])[:cfg['top_n']]
    rv = {c: 1.0 / sig[c][2] for c in rank}
    t = sum(rv.values())
    w = {c: rv[c] / t for c in rank}
    for _ in range(20):
        over = [c for c in w if w[c] > cfg['single']]
        if not over:
            break
        ex = sum(w[c] - cfg['single'] for c in over)
        for c in over:
            w[c] = cfg['single']
        rest = [c for c in w if w[c] < cfg['single']]
        sr = sum(w[c] for c in rest)
        if sr <= 0:
            break
        for c in rest:
            w[c] += ex * (w[c] / sr)
    for cl in set(CLUSTER.get(c, 'x') for c in w):
        grp = [c for c in w if CLUSTER.get(c, 'x') == cl]
        if len(grp) > 1 and sum(w[c] for c in grp) > cfg['cluster']:
            s2 = sum(w[c] for c in grp)
            for c in grp:
                w[c] = w[c] / s2 * cfg['cluster']
    pc = cfg.get('pair_cap')
    if pc:
        pr = [c for c in w if c in PAIR]
        s_p = sum(w[c] for c in pr)
        if len(pr) > 1 and s_p > pc:
            others = [c for c in w if c not in PAIR]
            if cfg.get('pair_mode') == 'realloc' and others:
                so = sum(w[c] for c in others)
                for c in others:
                    w[c] += (s_p - pc) * (w[c] / so)
                for c in pr:
                    w[c] = w[c] / s_p * pc
                for c in w:
                    if w[c] > cfg['single']:
                        w[c] = cfg['single']
            else:
                for c in pr:
                    w[c] = w[c] / s_p * pc
    cp = _cap(d, cfg, GAP)
    s3 = sum(w.values())
    if s3 > cp:
        w = {c: v / s3 * cp for c, v in w.items()}
    return w


def _signal_days(dates, cfg):
    last = {}
    for x in dates:
        last[x.strftime('%Y-%m')] = x
    ends = sorted(last.values())
    pos = {d: i for i, d in enumerate(dates)}
    out = set()
    for e in ends:
        j = pos[e] - cfg['early']
        if j >= 0:
            out.add(dates[j])
    return out


def run(start, end, cfg=None, trace=False, data_dir=None, gap_file=None, nav_file=None,
        exec_nav_file=None):
    """跑一段区间。trace=True 额外返回净值曲线与逐笔成交。

    nav_file      信号/指标用的净值链（默认公开累计净值）。
    exec_nav_file 成交与估值用的净值链；不传时与 nav_file 相同（原口径）。
                  用于「锚预测价做信号、实际净值成交」的决策层分轨。
    """
    cfg = dict(BASE if cfg is None else cfg)
    P, RET, VOL20, VOL60, MOM, GAP = load(data_dir, gap_file, nav_file)
    P_exec = None
    if exec_nav_file:
        P_exec = pd.read_csv(exec_nav_file, index_col=0, parse_dates=True).sort_index().ffill()
        P_exec = P_exec.reindex(P.index).ffill()
    cfg.setdefault('same_day', True)  # 缺省即 V2.0 口径
    pool = cfg['pool'] or list(P.columns)
    dates = [x for x in P.index if pd.Timestamp(start) <= x <= pd.Timestamp(end)]
    dm = _signal_days(dates, cfg)
    cash, pos, curve, trades = 1.0, {}, [], []
    rng = np.random.default_rng(cfg.get('seed', 0))
    noise = {}
    if cfg.get('sigma_k', 0) > 0:
        for c in pool:
            sd = (VOL20[c] * cfg['sigma_k']).reindex(dates)
            noise[c] = 1.0 + rng.normal(0, 1, len(dates)) * sd.fillna(0).values
    n_tr = n_ex = 0
    pend_exit, pend_pct, pend_rebal, below = [], {}, None, {}

    def px_at(d, c):
        src = P_exec if P_exec is not None else P
        v = src[c].loc[d] if c in src.columns else np.nan
        return np.nan if pd.isna(v) else float(v)

    for i, d in enumerate(dates):
        px = {c: px_at(d, c) for c in pool}
        pv0 = sum(pos[c]['sh'] * px[c] for c in pos if not pd.isna(px[c])) + cash

        for c in list(pend_exit):
            if c in pos and not pd.isna(px[c]):
                sh_q = pos[c]['sh'] * pend_pct.get(c, 1.0)
                cash += _sell_cash(pos, c, d, sh_q, px[c], cfg)
                n_ex += 1
                n_tr += 1
                trades.append(dict(d=str(d.date()), side='SELL', code=c,
                                   px=round(px[c], 4), amt=round(sh_q * px[c], 2),
                                   why=pos[c]['why']))
                pos[c]['sh'] -= sh_q
                if pos[c]['sh'] * px[c] < 1e-9:
                    pos.pop(c); below.pop(c, None)
        pend_exit, pend_pct = [], {}
        if pend_rebal is not None:
            w = pend_rebal
            for c in sorted(pos, key=lambda x: w.get(x, 0)):
                tgt = w.get(c, 0.0) * pv0
                cur = pos[c]['sh'] * px[c]
                if cur - tgt > cfg['band'] * pv0:
                    sh = min((cur - tgt) / px[c], pos[c]['sh'])
                    cash += _sell_cash(pos, c, d, sh, px[c], cfg)
                    pos[c]['sh'] -= sh
                    n_tr += 1
                    trades.append(dict(d=str(d.date()), side='TRIM', code=c,
                                       px=round(px[c], 4), amt=round(sh * px[c], 2),
                                       why='调仓'))
                    if pos[c]['sh'] * px[c] < 1e-9:
                        pos.pop(c); below.pop(c, None)
            for c in sorted(w, key=lambda x: -w[x]):
                cur = pos[c]['sh'] * px[c] if c in pos else 0.0
                amt = w[c] * pv0 - cur
                if amt > cfg['band'] * pv0 and amt * (1 + cfg['fee']) <= cash:
                    if c in pos:
                        pos[c]['sh'] += amt / px[c]
                        pos[c].setdefault('lots', []).append([d, amt / px[c]])
                    else:
                        pos[c] = dict(sh=amt / px[c], pk=px[c], buy=d, why='建仓', lots=[[d, amt / px[c]]])
                    cash -= amt * (1 + cfg['fee'])
                    n_tr += 1
                    trades.append(dict(d=str(d.date()), side='BUY', code=c,
                                       px=round(px[c], 4), amt=round(amt, 2),
                                       why='调仓'))
            pend_rebal = None

        trig, frac = [], {}
        pxs = {}
        for c in px:
            v_sig = P[c].loc[d] if c in P.columns else px[c]
            if pd.isna(v_sig):
                v_sig = px[c]
            pxs[c] = v_sig * (noise[c][i] if c in noise and not pd.isna(v_sig) else 1.0)
        for c in list(pos):
            m = _ma(P, d, cfg['ma'], c)
            if pd.isna(m) or pd.isna(px[c]) or pos[c]['buy'] == d:
                continue
            pk = max(pos[c]['pk'], px[c])
            pos[c]['pk'] = pk
            hit_ma = pxs[c] < m * (1 - cfg['xb'])
            hit_stop = pxs[c] / pk - 1 <= cfg['stop']
            hit_tp = cfg['tp_dev'] is not None and (pxs[c] / m - 1) > cfg['tp_dev']
            below[c] = below.get(c, 0) + 1 if hit_ma else 0
            if hit_stop:
                pos[c]['why'] = '止损'; trig.append(c); frac[c] = 1.0
            elif hit_tp:
                pos[c]['why'] = '止盈'; trig.append(c)
                frac[c] = 0.5 if cfg['tp_mode'] == 'trim' else 1.0
            elif below[c] >= cfg['ec']:
                mh = cfg.get('min_hold', 0)
                if mh and (d - pos[c]['buy']).days < mh:
                    continue  # 建仓未满 mh 天：破 MA 暂不出，避开 1.5% 惩罚性赎回费
                pos[c]['why'] = '破MA'; trig.append(c); frac[c] = 1.0

        rebal = None
        if d in dm:
            ma_now = {c: _ma(P, d, cfg['ma'], c) for c in pool}
            rebal = _weights(d, cfg, _signals(d, cfg, P, MOM, VOL20, VOL60, ma_now, pxs),
                             P, GAP)
        if d not in dm:
            cash *= (1 + cfg.get('cash_rate', 0.013)) ** (1 / 252)

        if cfg['same_day']:
            for c in trig:
                if c in pos and not pd.isna(px[c]):
                    sh_q = pos[c]['sh'] * frac.get(c, 1.0)
                    cash += _sell_cash(pos, c, d, sh_q, px[c], cfg)
                    n_ex += 1; n_tr += 1
                    trades.append(dict(d=str(d.date()), side='SELL', code=c,
                                       px=round(px[c], 4), amt=round(sh_q * px[c], 2),
                                       why=pos[c]['why']))
                    pos[c]['sh'] -= sh_q
                    if pos[c]['sh'] * px[c] < 1e-9:
                        pos.pop(c); below.pop(c, None)
            if rebal is not None:
                pv1 = sum(pos[c]['sh'] * px[c] for c in pos if not pd.isna(px[c])) + cash
                for c in sorted(pos, key=lambda x: rebal.get(x, 0)):
                    tgt = rebal.get(c, 0.0) * pv1
                    cur = pos[c]['sh'] * px[c]
                    if cur - tgt > cfg['band'] * pv1:
                        sh = min((cur - tgt) / px[c], pos[c]['sh'])
                        cash += _sell_cash(pos, c, d, sh, px[c], cfg)
                        pos[c]['sh'] -= sh
                        n_tr += 1
                        trades.append(dict(d=str(d.date()), side='TRIM', code=c,
                                           px=round(px[c], 4), amt=round(sh * px[c], 2),
                                           why='调仓'))
                        if pos[c]['sh'] * px[c] < 1e-9:
                            pos.pop(c); below.pop(c, None)
                for c in sorted(rebal, key=lambda x: -rebal[x]):
                    cur = pos[c]['sh'] * px[c] if c in pos else 0.0
                    amt = rebal[c] * pv1 - cur
                    if amt > cfg['band'] * pv1 and amt * (1 + cfg['fee']) <= cash:
                        if c in pos:
                            pos[c]['sh'] += amt / px[c]
                        else:
                            pos[c] = dict(sh=amt / px[c], pk=px[c], buy=d, why='建仓', lots=[[d, amt / px[c]]])
                        cash -= amt * (1 + cfg['fee'])
                        n_tr += 1
                        trades.append(dict(d=str(d.date()), side='BUY', code=c,
                                           px=round(px[c], 4), amt=round(amt, 2),
                                           why='调仓'))
        else:
            pend_exit, pend_pct = trig, dict(frac)
            if rebal is not None:
                pend_rebal = rebal

        mkt = sum(pos[c]['sh'] * px[c] for c in pos if not pd.isna(px[c]))
        curve.append(dict(d=str(d.date()), eq=mkt + cash, cash=cash,
                          hold={c: round(pos[c]['sh'] * px[c] / (mkt + cash), 4)
                                for c in pos}))

    s = pd.DataFrame(curve).set_index('d')['eq']
    s = s / s.iloc[0]
    r = s.pct_change().dropna()
    mdd = (s / s.cummax() - 1).min()
    ann = s.iloc[-1] ** (252 / len(s)) - 1
    res = dict(tot=round((s.iloc[-1] - 1) * 100, 2),
               ann=round(ann * 100, 2), mdd=round(mdd * 100, 2),
               calmar=round(abs(ann / mdd), 2) if mdd else 0,
               sharpe=round(ann / (r.std() * 252 ** .5), 2),
               trades=n_tr, exits=n_ex)
    return (res, s, curve, trades) if trace else res


def current(cfg=None, data_dir=None, gap_file=None, nav_file=None):
    """取最新一个交易日的状态快照：档位上限、持仓权重、现金、候选雷达。"""
    cfg = dict(BASE, same_day=True) if cfg is None else cfg
    P, RET, VOL20, VOL60, MOM, GAP = load(data_dir, gap_file, nav_file)
    asof = P.index[-1]
    dates = [x for x in P.index if x.year == asof.year]
    res, s, curve, trades = run(dates[0], asof, cfg, trace=True, data_dir=data_dir,
                                gap_file=gap_file, nav_file=nav_file)
    px = P.loc[asof]
    ma = {c: _ma(P, asof, cfg['ma'], c) for c in P.columns}
    sig = _signals(asof, cfg, P, MOM, VOL20, VOL60, ma)
    cap = _cap(asof, cfg, GAP)
    g_now, g_month = _gap_at(GAP, asof.strftime('%Y-%m'))
    hold = curve[-1]['hold']
    watch = []
    for c in P.columns:
        m, p = ma[c], px[c]
        watch.append(dict(code=c, cluster=CLUSTER.get(c, ''),
                          mom=None if pd.isna(MOM.loc[asof, c]) else round(MOM.loc[asof, c] * 100, 2),
                          px=None if pd.isna(p) else round(float(p), 4),
                          ma=None if pd.isna(m) else round(float(m), 4),
                          dev=None if pd.isna(m) or pd.isna(p) else round((p / m - 1) * 100, 2),
                          score=None if c not in sig else round(sig[c][1], 3),
                          passed=c in sig))
    return dict(asof=str(asof.date()), cap_pct=round(cap * 100, 1),
                gap=round(g_now, 4), gap_month=g_month,
                ytd=round((s.iloc[-1] - 1) * 100, 2), mdd=res['mdd'],
                calmar=res['calmar'], trades=res['trades'],
                hold={c: round(v * 100, 1) for c, v in hold.items()},
                cash=round(curve[-1]['cash'] / curve[-1]['eq'] * 100, 1),
                radar=watch)


if __name__ == '__main__':
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument('--gap', default=None,
                    help='gap.csv 路径（默认 engine/data/gap.csv）。'
                         '去前视对照：--gap engine/data/gap_lag1.csv')
    ap.add_argument('--nav', default=None,
                    help='净值池路径（默认 engine/data/pool_nav.csv = build_nav.py 生成的公开累计净值链）。'
                         '复权主口径：--nav engine/data/pool_nav_reinv.csv（README 第 3 节主表）')
    ap.add_argument('--exec-nav', default=None,
                    help='成交与估值用的净值池；不传时与 --nav 相同。'
                         '锚决策回测：--nav 锚预测链 --exec-nav 实际复权链')
    ap.add_argument('--fee-mode', default=None, choices=['flat', 'real'],
                    help='费用口径：flat=每次成交统一 0.2%%（默认，历史归档口径）；'
                         'real=按场外赎回费真实阶梯 + FIFO（<7 天 1.5%%，≥ 7 天 0）')
    ap.add_argument('--min-hold', type=int, default=None,
                    help='建仓后 N 个自然日内不触发破MA出场（避开 1.5%% 惩罚性赎回费），'
                         '默认 0=不启用；7 与赎回费 7 天门槛对齐，实测 7~15 为平台')
    ap.add_argument('--cash-rate', type=float, default=None,
                    help='现金年化收益率，默认 0.013；0.018 = 活期+与短债两层')
    a = ap.parse_args()
    cfg = dict(BASE, same_day=True)
    if a.fee_mode:
        cfg['fee_mode'] = a.fee_mode
    if a.cash_rate:
        cfg['cash_rate'] = a.cash_rate
    if a.min_hold:
        cfg['min_hold'] = a.min_hold
    for w, (a0, b0) in WINS.items():
        r = run(a0, b0, cfg, gap_file=a.gap, nav_file=a.nav, exec_nav_file=a.exec_nav)
        print(w, f"{r['tot']:+.2f}% / mdd {r['mdd']:.2f}% / Calmar {r['calmar']:.2f} / {r['trades']} 笔")
    st = current(cfg, gap_file=a.gap, nav_file=a.nav)
    print(json.dumps({k: v for k, v in st.items() if k != 'radar'},
                     ensure_ascii=False, indent=1))
