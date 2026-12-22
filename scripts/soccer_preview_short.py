"""今夜の欧州サッカー：いちばん意外な1試合だけの掛け合いの予告（12/22）。

これまでの予告は、ほとんど動かない表を52秒読む形で、平均視聴率が21〜31%だった
（data/analytics.json 11/15〜12/22）。主役を1つ決め、数字を動かして見せる。

材料が足りない日・検査に落ちた日は made=false を返し、これまでの予告をそのまま作る。
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEO = 'collespo_short.mp4'


def commands(narration, out, sanity, hold, kind='daily_soccer', video=VIDEO):
    return [
        ['sanity.py', '--strict', '--narration', str(narration), '--out', str(sanity), '--hold-record', str(hold), '--kind', kind],
        ['synthesize_narration.py', '--narration', str(narration), '--out-dir', str(out/'audio')],
        ['soccer_national_topics_render.py', '--out', str(out), '--video-name', video]]


def aside(path):
    """途中の原稿・音声・合格記録を、これまでの予告に使わない。消さずに名前を変えて残す。"""
    if path.exists():
        path.rename(path.with_name(f'{path.name}-story-{datetime.now():%H%M%S}'))


def make(args, runner=None):
    """作れたら True。"""
    import soccer_goal_short
    import soccer_preview_story as story
    runner = runner or (lambda command, env: subprocess.run(command, cwd=ROOT, check=True, env=env))
    material = story.choose(json.loads(args.games.read_text(encoding='utf8')))
    if not material:
        print('[info] 主役にできる試合が無いため、今までの予告を作ります')
        return False
    doc = story.narration(material)
    print('予告の主役:', doc['title'])
    text = json.dumps(doc, ensure_ascii=False, indent=2)+'\n'
    args.out.mkdir(parents=True, exist_ok=True)
    local = args.out/'narration.json'
    local.write_text(text, encoding='utf8')
    env = dict(os.environ, **soccer_goal_short.STORY_ENV)
    try:
        for script, *rest in commands(local, args.out, args.sanity, args.hold):
            runner([sys.executable, str(ROOT/'scripts'/script), *rest], env)
        if not (args.out/VIDEO).is_file():
            raise ValueError('動画ができていません')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('::warning::掛け合いの予告が作れないため、今までの形で作ります:', error)
        for path in (args.out, args.sanity, args.hold):
            aside(path)
        return False
    # 投稿・公開の確認・翌朝の結果は、これまでと同じ場所の原稿を読む。
    args.narration.parent.mkdir(parents=True, exist_ok=True)
    args.narration.write_text(local.read_text(encoding='utf8'), encoding='utf8')
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--games', type=Path, default=ROOT/'data/soccer_games.json')
    ap.add_argument('--narration', type=Path, default=ROOT/'build/soccer_narration.json')
    ap.add_argument('--out', type=Path, default=ROOT/'build/soccer')
    ap.add_argument('--sanity', type=Path, default=ROOT/'data/sanity_soccer.json')
    ap.add_argument('--hold', type=Path, default=ROOT/'build/sanity_soccer_hold.json')
    ap.add_argument('--github-output', type=Path)
    args = ap.parse_args(argv)
    os.environ.setdefault('COLLESPO_SOCCER_LOOK', 'v6')
    try:
        made = make(args)
    except Exception as error:      # 新しい形の不具合で、その日の予告を落とさない
        print('::warning::掛け合いの予告の材料が読めないため、今までの形で作ります:', type(error).__name__, error)
        made = False
    if args.github_output:
        with args.github_output.open('a', encoding='utf8') as stream:
            stream.write(f"made={'true' if made else 'false'}\n")
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    raise SystemExit(main())
