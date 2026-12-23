"""朝の結果：昨夜の日本人選手をまとめる掛け合い（12/23）。

夜中のゴール速報と同じ試合だけを読む形をやめ、夜全体を見せる。材料が足りない夜・検査に落ちた夜は
made=false を返し、これまでの結果の動画をそのまま作る。作り方は予告（soccer_preview_short）と同じ。
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import soccer_preview_short as short

ROOT = Path(__file__).resolve().parents[1]
VIDEO = 'collespo_soccer_results.mp4'


def make(args, runner=None):
    """作れたら True。"""
    import soccer_goal_short
    import soccer_results
    import soccer_results_story as story
    runner = runner or (lambda command, env: subprocess.run(command, cwd=ROOT, check=True, env=env))
    data = json.loads(args.data.read_text(encoding='utf8'))
    material = story.material(data)
    if not material:
        print('[info] 昨夜のまとめの材料が足りないため、今までの結果を作ります')
        return False
    soccer_results.validate_data(data)
    doc = story.narration(material)
    print('朝の結果:', doc['title'])
    args.out.mkdir(parents=True, exist_ok=True)
    local = args.out/'narration.json'
    local.write_text(json.dumps(doc, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    env = dict(os.environ, **soccer_goal_short.STORY_ENV)
    try:
        for script, *rest in short.commands(local, args.out, args.sanity, args.hold, kind='soccer_results', video=VIDEO):
            runner([sys.executable, str(ROOT/'scripts'/script), *rest], env)
        if not (args.out/VIDEO).is_file():
            raise ValueError('動画ができていません')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('::warning::昨夜のまとめが作れないため、今までの形で作ります:', error)
        for path in (args.out, args.sanity, args.hold):
            short.aside(path)
        return False
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, default=ROOT/'data/soccer_results.json')
    ap.add_argument('--out', type=Path, default=ROOT/'build/soccer_results')
    ap.add_argument('--sanity', type=Path, default=ROOT/'data/sanity_soccer_results.json')
    ap.add_argument('--hold', type=Path, default=ROOT/'build/sanity_hold_soccer_results.json')
    ap.add_argument('--github-output', type=Path)
    args = ap.parse_args(argv)
    os.environ.setdefault('COLLESPO_SOCCER_LOOK', 'v6')
    try:
        made = make(args)
    except Exception as error:      # 新しい形の不具合で、その朝の結果を落とさない
        print('::warning::昨夜のまとめの材料が読めないため、今までの形で作ります:', type(error).__name__, error)
        made = False
    if args.github_output:
        with args.github_output.open('a', encoding='utf8') as stream:
            stream.write(f"made={'true' if made else 'false'}\n")
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    raise SystemExit(main())
