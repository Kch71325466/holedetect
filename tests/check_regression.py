"""Run or compare the full December 28 regression suite against its verified replay."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'tests' / 'fixtures' / 'replay_20261228'
# Keep the acquisition, grading and image outputs. Timing and submission order vary.
OUTCOMES = (
    'group', 'template', 'source_hash', 'status', 'reason', 'holes', 'slugs',
    'phase', 'projection', 'locator',
)
FIELDS = OUTCOMES + (
    'filtered', 'cut', 'views',
    'panorama_hash', 'findings_hash', 'peak', 'flipped', 'angle', 'anomalies',
)


def load_run(folder):
    config = json.loads((folder / 'config.json').read_text(encoding='utf-8-sig'))
    rows = {}
    with (folder / 'results.jsonl').open(encoding='utf-8-sig') as stream:
        for line in stream:
            row = json.loads(line)
            key = row['id'], row['mode']
            if key in rows:
                raise ValueError(f'{folder} 重复记录 {key}')
            rows[key] = row
    if len(rows) != config['tests']:
        raise ValueError(f'{folder} 仅有 {len(rows)} 条记录，配置要求 {config["tests"]} 条')
    return config, rows


def differences(expected, actual, *, outcomes_only=False):
    old_config, old_rows = expected
    config, rows = actual
    settings = ('shape', 'tolerances', 'settings', 'modes')
    if not outcomes_only:
        settings += ('recipe',)
    for field in settings:
        if config[field] != old_config[field]:
            yield f'配置变化 {field}'
    for field in ('hole_min_confidence', 'body_locator'):
        if config['health'][field] != old_config['health'][field]:
            yield f'推理配置变化 {field}'
    for key in sorted(old_rows.keys() - rows.keys()):
        yield f'缺少 {key}'
    for key in sorted(rows.keys() - old_rows.keys()):
        yield f'多出 {key}'
    fields = OUTCOMES if outcomes_only else FIELDS
    for key in sorted(rows.keys() & old_rows.keys()):
        a, b = old_rows[key], rows[key]
        changed = [f for f in fields if a[f] != b[f]]
        if changed:
            yield f'{key[0]} {key[1]} 变化字段 {", ".join(changed)}'


def check(folder, reference=BASELINE, *, outcomes_only=False):
    if folder.resolve() == reference.resolve():
        raise ValueError('请提供新回放的目录')
    expected = load_run(reference)
    counts = Counter(r['group'] for r in expected[1].values())
    if counts != {'site': 99, 'old': 92}:
        raise ValueError(f'参考回放不完整 {counts}')
    actual = load_run(folder)
    errors = list(differences(expected, actual, outcomes_only=outcomes_only))
    # A new image algorithm may legitimately change pixels, but two identical
    # inputs processed in different orders must give identical geometry and findings.
    for (pipe, mode), row in actual[1].items():
        if mode in ('repeat2', 'repeat3'):
            first = actual[1][pipe, 'repeat1']
            if any(first[f] != row[f] for f in ('source_hash', 'panorama_hash', 'findings_hash', 'status')):
                errors.append(f'{pipe} {mode} 原图重复检测不一致')
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    scope = '判定、原因、孔数及孔皮检出' if outcomes_only else '判定、展开图及检测明细'
    print(f'191 次回放的{scope}与基准一致，同一输入重复检测一致。')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, help='包含 config.json 和 results.jsonl 的回放目录')
    parser.add_argument('--run', action='store_true', help='先在新目录运行全量回放')
    parser.add_argument('--reference', type=Path, default=BASELINE, help='经核验的对照数据目录')
    parser.add_argument('--outcomes-only', action='store_true', help='对比不同拼接方案时允许图像和几何细节改变')
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.run:
        if folder.exists():
            parser.error('请指定一个尚不存在的输出目录，以保留原结果')
        task = Path(__file__).with_name('simulate_repeatability.py').resolve()
        subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-u', str(task), str(folder)],
                       cwd=ROOT, check=True)
    try:
        return check(folder, args.reference, outcomes_only=args.outcomes_only)
    except (OSError, ValueError, KeyError) as error:
        print(f'回放数据无效 {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
