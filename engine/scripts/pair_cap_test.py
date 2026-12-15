# -*- coding: utf-8 -*-
"""黄金+原油合并暴露上限的对照实验（2026-12-15）

背景：000217 华安黄金ETF联接C 与 006476 南方原油C 在引擎里属「黄金」「原油」两个不同簇，
35% 同簇上限管不到两者合并。七年贡献里两只合计 81%，合并暴露峰值 38.7%（2025-02-10），
49 个交易日超过 35%。这里把「合并上限」当一条候选规则测，看它值不值得进版。

用法：
    python engine/scripts/pair_cap_test.py            # 公开累计净值链，基准 + 3 档 × 2 种处理
    python engine/scripts/pair_cap_test.py --gap engine/data/gap_lag1.csv

口径：同日成交、无噪声、无缓冲，窗口取引擎 WINS 里的 2020-26 与 2026。
两种处理：
    cash    —— 超限部分直接压掉变成现金（等价于只对商品袖套降杠杆）
    realloc —— 超限部分按权重回填给非商品持仓（再压单只 25%）

结论（2026-12-15）：两种处理、三档上限，**两条数据链全部变差**——
公开链 七年 +31.87% → 最差 +28.92%、Calmar 0.72 → 0.63~0.69；
复权链 七年 +39.65% → 最差 +35.82%、Calmar 0.90 → 0.85~0.89。
回撤只降 0.04~0.15pt（公开链 25% 档反而恶化到 −6.13%），属「买一份用不上的保险」。
因此不进版，改为观测项（见 README 已知限制第 10 条）。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import growth_v20 as g  # noqa: E402

VARIANTS = [
    ('基准（无合并上限）', {}),
    ('合计 ≤35% · 压成现金', dict(pair_cap=0.35)),
    ('合计 ≤30% · 压成现金', dict(pair_cap=0.30)),
    ('合计 ≤25% · 压成现金', dict(pair_cap=0.25)),
    ('合计 ≤35% · 回填其他', dict(pair_cap=0.35, pair_mode='realloc')),
    ('合计 ≤30% · 回填其他', dict(pair_cap=0.30, pair_mode='realloc')),
    ('合计 ≤25% · 回填其他', dict(pair_cap=0.25, pair_mode='realloc')),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gap', default=None, help='gap.csv 路径（默认 engine/data/gap.csv）')
    a = ap.parse_args()
    print('| 变体 | 七年累计 | 七年回撤 | Calmar | 笔数 | 2026 年内 | 2026 回撤 | Calmar |')
    print('|---|---|---|---|---|---|---|---|')
    for tag, extra in VARIANTS:
        cfg = dict(g.BASE, same_day=True, **extra)
        r7 = g.run(*g.WINS['2020-26'], cfg, gap_file=a.gap)
        r26 = g.run(*g.WINS['2026'], cfg, gap_file=a.gap)
        print('| %s | %+.2f%% | %.2f%% | %.2f | %d | %+.2f%% | %.2f%% | %.2f |'
              % (tag, r7['tot'], r7['mdd'], r7['calmar'], r7['trades'],
                 r26['tot'], r26['mdd'], r26['calmar']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
