# -*- coding: utf-8 -*-
"""卖出后 20 交易日复盘：影子账户卖点质量（可独立复现）

用法：
    python engine/scripts/exit_review.py                      # 用引擎重算 2026 影子成交流水并复盘
    python engine/scripts/exit_review.py --ledger ledger.csv   # 用已有流水复盘（需 d,side,code,px,w,why）
    python engine/scripts/exit_review.py --asof 2026-12-02 --horizon 20
    python engine/scripts/exit_review.py --save                # 顺手写出 engine/data/shadow_trades.csv

前置：先跑 python engine/scripts/build_nav.py 生成 engine/data/pool_nav.csv

口径：
    前向收益 ret_h  = 卖出日累计净值 → 其后第 h 个交易日累计净值
    基准    bench_h = 同期 005658 华夏沪深300ETF联接C 的前向收益
    超额    excess  = ret_h − bench_h
    金额影响 = w（成交时该笔在组合里的权重）× 本金 × ret_h（近似口径，本金默认 10 万，只看量级）
判据：ret_h ≤ −2% 判「该卖（躲跌）」；−2%~+3% 判「中性」；≥ +3% 判「偏早（闸门可能过严）」
输出：终端逐笔 + 按卖出理由（破MA/止损/止盈/调仓）汇总；--save 落盘成交流水
"""
import argparse
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import growth_v20 as g

BENCH = '005658'
NAMES = {'005658': '华夏沪深300ETF联接C', '005919': '天弘中证500ETF联接C',
         '007301': '国联安中证半导体ETF联接C', '001595': '天弘中证银行ETF联接C',
         '012644': '招商中证红利ETF联接C', '012349': '天弘恒生科技ETF联接C',
         '018044': '天弘纳斯达克100C', '000217': '华安黄金ETF联接C',
         '006476': '南方原油C', '007195': '长城短债C'}
VERDICT_DOWN, VERDICT_UP = -2.0, 3.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default='2026-01-02', help='影子账户起点')
    ap.add_argument('--asof', default=None, help='复盘截止日（默认数据最后一天）')
    ap.add_argument('--horizon', type=int, default=20, help='前向观察的交易日数')
    ap.add_argument('--capital', type=float, default=100000.0, help='本金（元），把权重折成金额影响')
    ap.add_argument('--ledger', default=None, help='已有成交流水 CSV；缺省则由引擎重算')
    ap.add_argument('--data-dir', default=None)
    ap.add_argument('--save', action='store_true', help='把成交流水写到 engine/data/shadow_trades.csv')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    ddir = a.data_dir or os.path.join(g.ROOT, 'data')
    if not os.path.exists(os.path.join(ddir, 'pool_nav.csv')):
        print('缺少 %s/pool_nav.csv：先跑 python engine/scripts/build_nav.py（维一直基金公开接口）' % ddir)
        return 1
    if a.ledger and not os.path.exists(a.ledger):
        print('缺少成交流水 %s：先跑 python engine/scripts/exit_review.py --save 生成' % a.ledger)
        return 1

    P, _, _, _, _, _ = g.load(data_dir=a.data_dir)
    asof = pd.Timestamp(a.asof) if a.asof else P.index[-1]
    asof = min(asof, P.index[-1])
    idx = P.index

    if a.ledger:
        led = pd.read_csv(a.ledger, dtype={'code': str})
    else:
        cfg = dict(g.BASE, same_day=True)
        r, s, cur, trades = g.run(a.start, asof, cfg, trace=True, data_dir=a.data_dir)
        led = pd.DataFrame(trades)
    if not len(led):
        print('没有成交流水可复盘')
        return 0

    if 'w' not in led.columns and 'amt' in led.columns:
        led = led.rename(columns={'amt': 'w'})   # 引擎的 amt 一列历来存的是权重，不是金额
    led['name'] = [NAMES.get(str(c), str(c)) for c in led['code']]
    if a.save:
        out_csv = os.path.join(g.ROOT, 'data', 'shadow_trades.csv')
        led[['d', 'side', 'code', 'name', 'px', 'w', 'why']].to_csv(out_csv, index=False, encoding='utf-8-sig')
        print('成交流水已写出 %s（%d 笔）' % (out_csv, len(led)))

    sells = led[led['side'].isin(['SELL', 'TRIM'])].copy()
    rows = []
    for t in sells.itertuples():
        d = pd.Timestamp(t.d)
        if d > asof or str(t.code) not in P.columns:
            continue
        try:
            i = idx.get_loc(d)
        except KeyError:
            continue
        code = str(t.code)
        rec = dict(d=str(d.date()), side=t.side, code=code, name=t.name, why=t.why,
                   px=float(t.px), w=round(float(t.w), 4), horizon=a.horizon)
        j = i + a.horizon
        if j >= len(idx):
            rec.update(status='待观察', done=len(idx) - 1 - i,
                       ret_sofar=round((float(P[code].iloc[-1]) / float(P[code].iloc[i]) - 1) * 100, 2))
            rows.append(rec)
            continue
        p0, p1 = float(P[code].iloc[i]), float(P[code].iloc[j])
        b0, b1 = float(P[BENCH].iloc[i]), float(P[BENCH].iloc[j])
        ret, bench = (p1 / p0 - 1) * 100, (b1 / b0 - 1) * 100
        verdict = ('该卖（躲跌）' if ret <= VERDICT_DOWN
                   else '偏早（闸门偏严）' if ret >= VERDICT_UP else '中性')
        rec.update(status='已复盘', d_review=str(idx[j].date()), px_h=round(p1, 4),
                   ret_h=round(ret, 2), bench_h=round(bench, 2), excess=round(ret - bench, 2),
                   pnl_if_held=round(float(t.w) * a.capital * ret / 100, 0), verdict=verdict)
        rows.append(rec)

    df = pd.DataFrame(rows)
    done = df[df['status'] == '已复盘'] if len(df) else df
    pend = df[df['status'] == '待观察'] if len(df) else df
    summary = {}
    if len(done):
        summary = done.groupby('why').agg(
            n=('ret_h', 'size'), 均值=('ret_h', 'mean'), 中位=('ret_h', 'median'),
            躲跌率=('ret_h', lambda s: (s <= VERDICT_DOWN).mean() * 100),
            平均超额=('excess', 'mean'), 金额影响=('pnl_if_held', 'sum')).round(2).to_dict(orient='index')

    if a.json:
        print(json.dumps(dict(asof=str(asof.date()), horizon=a.horizon, n_done=len(done),
                              n_pending=len(pend), summary=summary), ensure_ascii=False, indent=1, default=str))
        return 0

    print('卖出后 %d 交易日复盘  截至 %s  成交 %d 笔（SELL+TRIM）'
          % (a.horizon, asof.date(), len(sells)))
    print('已到窗口 %d 笔 / 待观察 %d 笔\n' % (len(done), len(pend)))
    if len(done):
        for t in done.sort_values('d').itertuples():
            print('  %s  %-26s %-4s 卖 %-8s 20日后 %-8s 前向 %6.2f%%  基准 %6.2f%%  超额 %6.2f%%  %s'
                  % (t.d, t.name, t.why, t.px, t.px_h, t.ret_h, t.bench_h, t.excess, t.verdict))
        print('\n按卖出理由汇总（前向收益，%；金额影响＝权重×本金×前向收益，仅看量级）')
        print('%-6s%4s%8s%8s%8s%10s%10s' % ('理由', '笔数', '均值', '中位', '躲跌率', '平均超额', '金额影响'))
        for k, v in sorted(summary.items(), key=lambda x: -x[1]['n']):
            print('%-6s%4d%8.2f%8.2f%7.1f%%%10.2f%10.0f'
                  % (k, int(v['n']), v['均值'], v['中位'], v['躲跌率'], v['平均超额'], v['金额影响']))
        print('\n判据：前向 ≤%.0f%% 判该卖；≥+%.0f%% 判偏早。' % (VERDICT_DOWN, VERDICT_UP))
    if len(pend):
        print('\n待观察（不足 %d 个交易日）：' % a.horizon + '、'.join(
            '%s %s(已%d日 %+.2f%%)' % (t.d, t.name, t.done, t.ret_sofar) for t in pend.itertuples()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
