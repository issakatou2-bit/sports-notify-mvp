"""音声から確定した字幕の時刻を、長編の札と章の扉で共有する。"""
from itertools import groupby
import re

from PIL import ImageDraw

import fact_motion as fm
import longform_v2_week as week


def plan(timeline):
    """台本は検査・表紙と共用。描画用の写しだけに時刻を付ける。"""
    previous = None
    for view, group in groupby(timeline, key=lambda r: (r['panel'] or {}).get('v2')):
        rows = list(group)
        layout = (view or {}).get('layout')
        player = layout in ('week_matches', 'week_rates', 'week_bars') and not view.get('summary')
        if not player and (layout != 'week_story' or view.get('chart') not in (
                'big', 'pair', 'triple', 'months', 'games', 'bars', 'dots', 'table')):
            previous = None
            continue
        first = rows[0]
        talks = [r for r in rows if r['seg'].get('kind') not in ('intro', 'outro')]
        start = first['start']
        reveal = start
        if talks and not player:
            lead = talks[0]['seg']
            if lead['speaker'] == 3 and ('？' in lead['text'] or '?' in lead['text']):
                reveal = next((r['start'] for r in talks if r['seg']['speaker'] == 2),
                              rows[-1]['start'] + rows[-1]['dur'])
        pages = []
        for row in talks:
            seg = row['seg']
            lines = seg.get('_lines') or [seg['text']]
            if row['start'] >= reveal:
                duration = min(row['dur'], (seg.get('duration') or row['dur']) * seg.get('_share', 1))
                pages.append((row['start'], None))
                pages.extend((row['start'] + offset, part)
                             for offset, part in fm.timed_parts([''.join(lines)], duration))
        motion = dict(start=start, reveal=reveal, pages=pages, transition=start)
        if player:
            for row in rows:
                row['panel'] = dict(row['panel'], _player_pages=pages)
            previous = None
            continue
        if previous and first['chapter_start'] and start - previous['reveal'] >= week.WIPE:
            motion['transition'] = start - week.WIPE
            previous['door'] = (motion['transition'], first['seg'])
        for row in rows:
            row['panel'] = dict(row['panel'], _story=motion)
        previous = motion


def player_focus(im, board, clock, pages):
    if board.subjects:
        rows, rects = zip(*board.subjects)
        focus(im, clock, rows, pages, rects, dim=.23)


def subjects(v):
    kind, data = v['chart'], v['data']
    if kind == 'table':
        return list(zip(*data)) if len(data) == 2 else data[1:]
    if kind == 'months':
        return [(r[0], '') for r in data[1:]]
    if kind == 'games':
        return [(re.sub(r'(\d+)/(\d+)', r'\1月\2日', date), date, '最後の登板' if i == len(data)-1 else '')
                for i, (date, _) in enumerate(data)]
    return data


def boxes(v):
    x, y, right, bottom = week.X0, week.Y0+110, week.X1, week.Y1
    data = v['data']
    if v['chart'] in ('pair', 'triple', 'big'):
        w = (right-x+20)//len(data)
        return [(x+i*w, y, x+(i+1)*w-20, bottom) for i in range(len(data))]
    if v['chart'] == 'games':
        cols = (len(data)+1)//2
        w = (right-x)//cols
        return [(x+i%cols*w, y+i//cols*322, x+(i%cols+1)*w-10, y+i//cols*322+305) for i in range(len(data))]
    spots = week.places(y, bottom, len(data), 10, 205)
    if v['chart'] == 'table':
        if len(data) == 2:
            w = (right-x)/len(data[0])
            return [(x+i*w, y, x+(i+1)*w, spots[-1][0]+spots[-1][1]) for i in range(len(data[0]))]
        spots = spots[1:]
    return [(x, top, right, top+h) for top, h in spots]


def focus(im, clock, rows, pages, rects, radius=16, dim=fm.DIM):
    keep, marks = fm.weights(clock, rows, pages)
    d = ImageDraw.Draw(im, 'RGBA')
    for box, light, mark in zip(rects, keep, marks):
        if light < 1:
            d.rounded_rectangle(box, radius, fill=fm.GROUND+(round(255*dim*(1-light)),))
        if mark:
            d.rounded_rectangle(box, radius, outline=week.s2.ACCENT+(round(235*mark),), width=3)
    im.info['fact_spotlight'] = fm.active(clock, rows, pages)


def paint(im, v, motion, clock):
    waiting = clock < motion['reveal']
    rows = subjects(v)
    view = dict(v, _waiting=waiting, _follow=bool(rows))
    if waiting:
        view.pop('aside', None)
    board = week.stage(view)
    # 問いの間も答えの頭も同じ座標。前の絵を重ねず、全行を最初のコマから読めるようにする。
    board.paste(im, board.end)
    im.info['fact_waiting'] = waiting
    if waiting:
        return False
    import story_panels
    pages = motion['pages']
    keep = fm.weights(clock, rows, pages)[0] if board.series else []
    entering = story_panels.animate(im, board, clock-motion['reveal'], keep)
    if not board.series and len(rows) > 1:
        focus(im, clock, rows, pages, boxes(v), week.RADIUS if v['chart'] in ('pair','triple','games') else 16)
    return entering
