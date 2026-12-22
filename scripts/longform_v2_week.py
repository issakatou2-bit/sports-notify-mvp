"""週まとめの長尺の画面（longform_v2 の見た目で、得点の経過・比べ・リーグ別・順位・次の試合）。

12/22 本人「登録者を増やすために刷新」。それまでは小さい字の一覧を読み上げるだけだった。
どの関数も (d, v) を受け、AREA の中だけに描く。入らなければ省略せず止める（longform_v2.fit と同じ）。
"""
import longform_v2 as v2
import style_v2 as s2

X0, Y0, X1, Y1 = v2.AREA


def _text(d, xy, text, size, width, color=s2.WHITE, weight='Bold', anchor='lm', minimum=22):
    f, size = v2.fit(d, text, size, width, weight, minimum)
    d.text(xy, text, font=f, fill=color, anchor=anchor)
    return d.textlength(str(text), font=f)


def _rows(top, bottom, count, gap, limit):
    height = min(limit, (bottom - top - gap * (count - 1)) // max(1, count))
    return [(top + i * (height + gap), height) for i in range(count)]


def hook(d, v):
    """冒頭と締め：左に大きな数字、右に名前と内容。"""
    v2.card(d, v2.AREA)
    d.text((X0 + 60, Y0 + 50), v['lead'], font=s2.jp(36, 'Bold'), fill=s2.GREY)
    base = Y0 + 430
    v2.number_with_unit(d, X0 + 52, base, v['big'], v['unit'], 320, s2.ACCENT, 84)
    _text(d, (X0 + 64, base + 64), v['label'], 46, 520)
    col = X0 + 640
    d.line((col - 40, Y0 + 60, col - 40, Y1 - 60), fill=v2.CARD_LINE, width=2)
    rows = v['rows']
    for (y, h), (name, note) in zip(_rows(Y0 + 60, Y1 - 60, len(rows), 16, 190), rows):
        size = min(60, h // 2 - 8)
        _text(d, (col, y + h * .32), name, size, X1 - col - 50, weight='Black')
        _text(d, (col, y + h * .74), note, round(size * .62), X1 - col - 50, s2.GREY, 'Medium')


def _score(d, y, h, v, size, name_size):
    """ホーム 数字 - 数字 アウェー。日本人選手のクラブが勝った側だけ黄。"""
    mid = (X0 + X1) // 2
    number = s2.num(size)
    d.text((mid, y + h // 2), '-', font=number, fill=s2.GREY, anchor='mm')
    for sign, side in ((-1, 'home'), (1, 'away')):
        row = v[side]
        d.text((mid + sign * size * .72, y + h // 2), str(row['score']), font=number,
               fill=s2.ACCENT if row.get('on') else s2.WHITE, anchor='mm')
        edge = mid + sign * size * 1.2
        _text(d, (edge, y + h // 2), row['name'], name_size, abs(edge - (X0 if sign < 0 else X1)) - 40,
              weight='Black', anchor='rm' if sign < 0 else 'lm')


def goal(d, v):
    """得点の経過。日本人選手の得点・アシストの行だけ明るい。"""
    v2.heading(d, v['title'], False)
    box = (X0, Y0 + 72, X1, Y0 + 262)
    v2.card(d, box)
    _score(d, box[1], box[3] - box[1], v, 130, 50)
    rows = v['events']
    for (y, h), row in zip(_rows(Y0 + 284, Y1, len(rows), 12, 140), rows):
        on = row['on']
        d.rectangle((X0, y, X1, y + h), fill=v2.FOCUS if on else v2.CARD)
        if on:
            d.rectangle((X0, y, X0 + 8, y + h), fill=s2.ACCENT)
        size = min(66, h - 18)
        d.text((X0 + 230, y + h // 2), row['minute'], font=s2.num(size), fill=s2.ACCENT if on else v2.LABEL, anchor='rm')
        d.text((X0 + 238, y + h // 2 + size * .12), '分', font=s2.jp(round(size * .5), 'Bold'), fill=v2.LABEL, anchor='lm')
        width = _text(d, (X0 + 310, y + h // 2), row['who'], round(size * .86) if on else round(size * .66), 640,
                      s2.WHITE if on else v2.LABEL, 'Black' if on else 'Medium', minimum=20)
        if row.get('label'):
            _text(d, (X1 - 40, y + h // 2), row['label'], round(size * .78), X1 - X0 - 400 - width,
                  s2.ACCENT, 'Black', 'rm')


def games(d, v):
    """リーグの試合の一覧。いま話している試合だけ明るい。"""
    v2.heading(d, v['title'], False)
    rows = v['games']
    for (y, h), row in zip(_rows(Y0 + 72, Y1, len(rows), 14, 190), rows):
        on = row['id'] == v['focus']
        d.rectangle((X0, y, X1, y + h), fill=v2.FOCUS if on else v2.CARD)
        if on:
            d.rectangle((X0, y, X0 + 8, y + h), fill=s2.ACCENT)
        color = s2.WHITE if on else v2.LABEL
        size = min(66, h // 2 - 4)
        top = y + h * .32
        mid = X0 + 470
        score = f"{row['home']['score']} - {row['away']['score']}"
        d.text((mid, top), score, font=s2.num(size), fill=s2.ACCENT if on else color, anchor='mm')
        half = d.textlength(score, font=s2.num(size)) / 2 + 24
        _text(d, (mid - half, top), row['home']['name'], 36, 470 - half - 30, color, anchor='rm', minimum=20)
        _text(d, (mid + half, top), row['away']['name'], 36, 470 - half - 30, color, anchor='lm', minimum=20)
        _text(d, (X1 - 36, top), row['note'], 28, 370, s2.GREY, 'Medium', 'rm', minimum=18)
        _text(d, (X0 + 40, y + h * .76), row['people'], min(36, h // 3), X1 - X0 - 80, color, 'Bold', minimum=20)


def bars(d, v):
    """選手ごとの比べ。棒の長さは数に比例。"""
    v2.heading(d, v['title'], False)
    rows = v['rows']
    top = max(r['value'] for r in rows)
    left, full = X0 + 400, X1 - X0 - 400 - 190
    for (y, h), row in zip(_rows(Y0 + 82, Y1 - 50, len(rows), 20, 118), rows):
        on = row['value'] == top
        _text(d, (X0 + 370, y + h * .34), row['name'], 44, 350, s2.WHITE if on else v2.LABEL, 'Black', 'rm')
        _text(d, (X0 + 370, y + h * .78), row['note'], 26, 350, s2.GREY, 'Medium', 'rm', minimum=18)
        d.rectangle((left, y + 14, left + full, y + h - 14), fill=v2.CARD)
        end = left + round(full * row['value'] / top)
        d.rectangle((left, y + 14, end, y + h - 14), fill=s2.ACCENT if on else s2.BAR_OFF)
        v2.number_with_unit(d, end + 22, y + h // 2 + 28, row['value'], v['unit'], 72, s2.ACCENT if on else s2.WHITE, 30)
    d.text((X0, Y1 - 14), v['note'], font=s2.jp(24, 'Medium'), fill=s2.GREY, anchor='ls')


def ranks(d, v):
    """日本人選手のいるクラブの順位。左が上位、右が下位。"""
    v2.heading(d, v['title'], False)
    width = (X1 - X0 - 28) // 2
    for column, (head, rows) in enumerate(v['columns']):
        x = X0 + column * (width + 28)
        d.text((x + 4, Y0 + 104), head, font=s2.jp(34, 'Bold'), fill=s2.GREY, anchor='lm')
        for (y, h), row in zip(_rows(Y0 + 140, Y1, len(rows), 14, 170), rows):
            on = row.get('on')
            d.rectangle((x, y, x + width, y + h), fill=v2.FOCUS if on else v2.CARD)
            if on:
                d.rectangle((x, y, x + 8, y + h), fill=s2.ACCENT)
            v2.number_with_unit(d, x + 34, y + h // 2 + 32, row['rank'], '位', 84, s2.ACCENT if on else s2.WHITE, 30)
            _text(d, (x + 200, y + h * .27), row['club'], 40, width - 220, weight='Black')
            _text(d, (x + 200, y + h * .55), row['league'], 25, width - 220, s2.GREY, 'Medium', minimum=18)
            _text(d, (x + 200, y + h * .80), row['people'], 27, width - 220, v2.LABEL, 'Bold', minimum=18)


def fixtures(d, v):
    """次の試合。日付・対戦・日本人選手。"""
    v2.heading(d, v['title'], False)
    rows = v['rows']
    for (y, h), row in zip(_rows(Y0 + 82, Y1 - 44, len(rows), 14, 150), rows):
        on = row.get('on')
        d.rectangle((X0, y, X1, y + h), fill=v2.FOCUS if on else v2.CARD)
        if on:
            d.rectangle((X0, y, X0 + 8, y + h), fill=s2.ACCENT)
        d.text((X0 + 40, y + h // 2), row['date'], font=s2.num(min(66, h - 30)), fill=s2.ACCENT, anchor='lm')
        _text(d, (X0 + 260, y + h * .33), row['match'], 42, 800, weight='Black')
        _text(d, (X0 + 260, y + h * .74), row['people'], 30, 800, v2.LABEL, 'Medium')
        if row.get('tag'):
            _text(d, (X1 - 36, y + h // 2), row['tag'], 32, 250, s2.ACCENT, 'Black', 'rm')
    d.text((X0, Y1 - 8), v['note'], font=s2.jp(24, 'Medium'), fill=s2.GREY, anchor='ls')


def people(d, v):
    """出場の無かった選手。名前とクラブ、分かっている事情。"""
    v2.heading(d, v['title'], False)
    rows = v['rows']
    cols = 1 if len(rows) <= 5 else 2
    lines = -(-len(rows) // cols)
    width = (X1 - X0 - 20 * (cols - 1)) // cols
    places = _rows(Y0 + 82, Y1, lines, 14, 130)
    for i, row in enumerate(rows):
        x, (y, h) = X0 + (i // lines) * (width + 20), places[i % lines]
        d.rectangle((x, y, x + width, y + h), fill=v2.CARD)
        room = width - 60
        if cols == 1:
            _text(d, (x + 36, y + h * .35), row['name'], 42, 560, weight='Black')
            _text(d, (x + 36, y + h * .76), row['club'], 27, 560, s2.GREY, 'Medium')
            _text(d, (x + width - 36, y + h // 2), row['note'], 34, 640, s2.ACCENT if row['on'] else v2.LABEL, anchor='rm')
        else:
            _text(d, (x + 30, y + h * .32), f"{row['name']}　{row['club']}", 34, room, minimum=18)
            _text(d, (x + 30, y + h * .74), row['note'], 26, room, s2.ACCENT if row['on'] else s2.GREY, 'Medium', minimum=18)


LAYOUTS = dict(week_hook=hook, week_goal=goal, week_games=games, week_bars=bars,
               week_ranks=ranks, week_fixtures=fixtures, week_people=people)
