"""順位争い：日本人選手のクラブ1つを主役にした掛け合いのショート（12/23）。

材料が足りない日・検査に落ちた日は made=false を返し、これまでの順位表の動画をそのまま作る。
作り方は予告（soccer_preview_short）と同じ。
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import soccer_preview_short as short

ROOT = Path(__file__).resolve().parents[1]
VIDEO = 'collespo_morning_soccer_race.mp4'


def make(args, runner=None):
    """作れたら True。"""
    import soccer_goal_short
    import soccer_race_story as story
    runner = runner or (lambda command, env: subprocess.run(command, cwd=ROOT, check=True, env=env))
    preview, data = (json.loads(p.read_text(encoding='utf8')) for p in (args.preview, args.race))
    material = story.material(preview, data)
    if not material:
        print('[info] 主役にできる日本人選手のクラブが無いため、今までの順位争いを作ります')
        return False
    doc = story.narration(material)
    print('順位争い:', doc['title'])
    args.out.mkdir(parents=True, exist_ok=True)
    local = args.out/'narration.json'
    local.write_text(json.dumps(doc, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    env = dict(os.environ, **soccer_goal_short.STORY_ENV)
    try:
        for script, *rest in short.commands(local, args.out, args.sanity, args.hold, kind='soccer_race', video=VIDEO):
            runner([sys.executable, str(ROOT/'scripts'/script), *rest], env)
        if not (args.out/VIDEO).is_file():
            raise ValueError('動画ができていません')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('::warning::順位争いの掛け合いが作れないため、今までの形で作ります:', error)
        for path in (args.out, args.sanity, args.hold):
            short.aside(path)
        return False
    # 投稿と記録は、これまでと同じ場所の原稿を読む。
    args.narration.parent.mkdir(parents=True, exist_ok=True)
    args.narration.write_text(local.read_text(encoding='utf8'), encoding='utf8')
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--preview', type=Path, default=ROOT/'data/soccer_preview.json')
    ap.add_argument('--race', type=Path, default=ROOT/'data/soccer_race.json')
    ap.add_argument('--narration', type=Path, default=ROOT/'build/race_narration.json')
    ap.add_argument('--out', type=Path, default=ROOT/'build/race')
    ap.add_argument('--sanity', type=Path, default=ROOT/'data/sanity_race.json')
    ap.add_argument('--hold', type=Path, default=ROOT/'build/sanity_hold_race.json')
    ap.add_argument('--github-output', type=Path)
    args = ap.parse_args(argv)
    os.environ.setdefault('COLLESPO_SOCCER_LOOK', 'v6')
    try:
        made = make(args)
    except Exception as error:      # 新しい形の不具合で、その日の順位争いを落とさない
        print('::warning::順位争いの掛け合いの材料が読めないため、今までの形で作ります:', type(error).__name__, error)
        made = False
    if args.github_output:
        with args.github_output.open('a', encoding='utf8') as stream:
            stream.write(f"made={'true' if made else 'false'}\n")
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    raise SystemExit(main())
