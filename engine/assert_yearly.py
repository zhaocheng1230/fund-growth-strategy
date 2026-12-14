# -*- coding: utf-8 -*-
"""逐年贡献表的回归断言：锁死逐年收益/回撤/暴露/笔数，并校验分解闭合与残差量级。

用法：
    python engine/assert_yearly.py              # 校逐年表（默认同月 gap 口径）
    python engine/assert_yearly.py --update     # 重生成基准 engine/expected_yearly.json

口径说明：逐年表跑的是引擎默认 gap（同月）。滞后 1 月口径的区间数字由 `assert_v20.py --no-lookahead` 锁，
逐年表不再重复；要单独看滞后口径的逐年表，直接 `yearly_contrib.py` 手动换数据后人工比对。

为什么需要它：`assert_v20.py` 只锁五个区间的累计数字。逐年表是另一套聚合（分年切片 + 标的分解），
引擎里权重索引、现金计息、再平衡时点任何一处改动，都可能让逐年表整体漂移而区间总数不变 —— 2026-12-14
就出过一次：「平均暴露」年年打印 0.0%（hold 构造丢了日期索引）、标的贡献全为空、残差吞掉全部收益，
而区间累计数字完全正常。这里把逐年表单独锁死。

检查项：
  1) 七年累计与笔数；
  2) 每一年的 收益 / 回撤 / 平均暴露 / 笔数 / 灾档月数（百分比容差 0.05，离散量严格相等）；
     —— 平均暴露是最灵敏的一格：权重索引一错就会掉到 0.0%；
  3) 结构：当年收益 = Σ标的贡献 + 现金 + 残差（只允许 0.02pt 的舍入差）；
  4) 残差量级：每年残差必须落在 −2.5 ~ +0.5pt，超界说明分解口径被改坏（残差吞收益的典型症状）。

实现：直接调用 `engine/scripts/yearly_contrib.py --json` 取结果，保证断言与被断言的代码是同一份。
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.join(ROOT, 'expected_yearly.json')
SCRIPT = os.path.join(ROOT, 'scripts', 'yearly_contrib.py')


def run_once(data_dir=None, start='2020-01-02', end='2026-12-02'):
    cmd = [sys.executable, SCRIPT, '--json', '--start', start, '--end', end]
    if data_dir:
        cmd += ['--data-dir', data_dir]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError((p.stdout or '') + (p.stderr or ''))
    return json.loads(p.stdout)


def compact(res):
    """只留被断言用到的字段，基准文件保持小巧可读。"""
    return dict(total=res['total'],
                trades=sum(d['trades'] for d in res['years'].values()),
                years={y: dict(ret=d['ret'], mdd=d['mdd'], exposure=d['exposure'],
                               trades=d['trades'], disaster_months=d['disaster_months'])
                       for y, d in res['years'].items()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tol', type=float, default=0.05)
    ap.add_argument('--update', action='store_true')
    ap.add_argument('--data-dir', default=None)
    a = ap.parse_args()

    res = run_once(a.data_dir)

    if a.update:
        json.dump({'window': compact(res)}, open(EXP, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        print('已写入基准：%s' % EXP)
        return 0

    exp = json.load(open(EXP, encoding='utf-8'))['window']
    fails = []
    r, e = res, exp
    name = '同月 gap'
    print('\n口径：%s' % name)
    if abs(r['total'] - e['total']) > a.tol:
        fails.append('%s 七年累计：实得 %+.2f ≠ 基准 %+.2f' % (name, r['total'], e['total']))
    r_trades = sum(d['trades'] for d in r['years'].values())
    if r_trades != e['trades']:
        fails.append('%s 七年笔数：实得 %d ≠ 基准 %d' % (name, r_trades, e['trades']))
    for y, ey in e['years'].items():
        ry = r['years'].get(y)
        if ry is None:
            fails.append('%s %s 年缺失' % (name, y))
            continue
        if abs(ry['ret'] - ey['ret']) > a.tol:
            fails.append('%s %s 收益：实得 %+.2f ≠ 基准 %+.2f' % (name, y, ry['ret'], ey['ret']))
        if abs(ry['mdd'] - ey['mdd']) > 0.1:
            fails.append('%s %s 回撤：实得 %.2f ≠ 基准 %.2f' % (name, y, ry['mdd'], ey['mdd']))
        if abs(ry['exposure'] - ey['exposure']) > 0.1:
            fails.append('%s %s 平均暴露：实得 %.1f%% ≠ 基准 %.1f%%'
                         % (name, y, ry['exposure'], ey['exposure']))
        if ry['trades'] != ey['trades']:
            fails.append('%s %s 笔数：实得 %d ≠ 基准 %d' % (name, y, ry['trades'], ey['trades']))
        if ry['disaster_months'] != ey['disaster_months']:
            fails.append('%s %s 灾档月：实得 %d ≠ 基准 %d'
                         % (name, y, ry['disaster_months'], ey['disaster_months']))
        close = ry['ret'] - (sum(ry['contrib'].values()) + ry['cash'] + ry['resid'])
        if abs(close) > 0.02:
            fails.append('%s %s 分解不闭合：差 %.3f' % (name, y, close))
        if not (-2.5 <= ry['resid'] <= 0.5):
            fails.append('%s %s 残差 %.2f 超出 −2.5~+0.5pt 合理带' % (name, y, ry['resid']))
        print('  %s  %+6.2f%% / %6.2f%% / 暴露 %4.1f%% / %2d笔 / 灾档%2d月 ｜ 基准 %+6.2f%% / %6.2f%% / %4.1f%%'
              % (y, ry['ret'], ry['mdd'], ry['exposure'], ry['trades'], ry['disaster_months'],
                 ey['ret'], ey['mdd'], ey['exposure']))

    if fails:
        print('\n失败 %d 项：' % len(fails))
        for x in fails:
            print('  - ' + x)
        return 1
    print('\n结果：全部通过（百分比容差 ±%.2f 百分点，笔数/灾档月严格相等）' % a.tol)
    return 0


if __name__ == '__main__':
    sys.exit(main())
