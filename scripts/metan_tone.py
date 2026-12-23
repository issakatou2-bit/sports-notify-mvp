"""四国めたんの台詞の語尾。散歩 sanpo/gobi.py の BAD / FIX 方式を参照。"""
import os
import re


GUIDANCE = (
    "四国めたんは柔らかい口調で、語尾は「のよ」「よ」「わ」「わね」「かしら」「しましょう」。"
    "「です」「ます」「でした」「ました」「でしょう」「ください」「だよ」「だね」「しよう」は使わない。"
    "ずんだもんは「のだ」口調で、視聴者がその場で感じる疑問・驚き・突っ込みを先に言う。"
    "めたんは確認済みの数字で答え、ずんだもんは数字を聞いて自分の予想を問いとして返せる。"
    "話をつなぐだけの「見えてきたのだ」や答えの言い直しは使わない。"
    "意外な表情を指定するときは、次か次の次の台詞で理由を分かるようにする。"
)
# ショートの締め。理由つきの4種を日本時間の日付で日替わり（本人 11/28「登録や高評価への誘導も」）。
# どれも実測3.2秒以内（めたん 1.8〜2.1秒、雨衣の敬語 1.95〜2.46秒、11/28 VOICEVOX 0.25.2）。
# 1日の中では全部同じ文（台本の検査と画面が同じ文を前提にしているため）。
OUTROS = (
    ('高評価と登録、よろしくね。', '高評価と登録、お願いします。'),
    ('明日の数字も見るなら、登録してね。', '明日の数字も見るなら、登録をお願いします。'),
    ('なるほどと思ったら、高評価してね。', 'なるほどと思ったら、高評価をお願いします。'),
    ('毎日の数字は、登録して追ってね。', '毎日の数字は、登録して追ってください。'),
)


def run_day(now=None):
    """この実行の日付（日本時間）。最初に見た日を RUNNER_TEMP に残し、作る途中で0時をまたいでも変えない。

    12/24 0:00、台本を23時台に作り、点検が0時を過ぎて、締めの文だけが食い違って止まった。
    """
    from datetime import date, datetime, timedelta, timezone
    from pathlib import Path
    today = (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=9))).date()
    folder = os.getenv('RUNNER_TEMP')
    if not folder:
        return today
    kept = Path(folder)/'collespo_run_day.txt'
    try:
        with open(kept, 'x', encoding='utf-8') as f:
            f.write(today.isoformat())
    except OSError:
        pass
    try:
        return date.fromisoformat(kept.read_text(encoding='utf-8').strip())
    except (OSError, ValueError):
        return today


def outro_index(day=None):
    """本番（GitHub の流れ）だけ日替わり。手元と試験（COLLESPO_OUTRO_ROTATE=off）は最初の文。"""
    if day is None:
        if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('COLLESPO_OUTRO_ROTATE', 'on') == 'off':
            return 0
        day = run_day()
    return day.toordinal() % len(OUTROS)


SHORT_OUTRO, POLITE_SHORT_OUTRO = OUTROS[outro_index()]
END = r"(?=[ \t]*(?:[。！？!?…\n]|$))"
BAD = re.compile(
    r"(?:です(?:ね|よ|か)?|ます(?:ね|よ|か)?|でした(?:ね|よ|か)?|ました(?:ね|よ|か)?"
    r"|(?<!ま)でしょう(?:か|ね)?|ください(?:ね|よ)?|(?<!ま)だよね?|(?<!ま)だね|しよう(?:か|ね)?)" + END
)
FIX = tuple((re.compile(pattern + END), replacement) for pattern, replacement in (
    (r"どうでしょうか?", "どうかしら"),
    (r"でしょう(?:か|ね)?", "かしら"),
    (r"ていました", "ていたわ"),
    (r"ています", "ているわ"),
    (r"ていましたね", "ていたわね"),
    (r"てください(?:ね)?", "てね"),
    (r"上回ります", "上回るわ"),
    (r"上回りました", "上回ったわ"),
    (r"勝ちました", "勝ったわ"),
    (r"敗れました", "敗れたわ"),
    (r"引き分けました", "引き分けたわ"),
    (r"話しました", "話したわ"),
    (r"決めました", "決めたわ"),
    (r"認められました", "認められたわ"),
    (r"しました", "したわ"),
    (r"紹介します", "紹介するわ"),
    (r"お伝えします", "お伝えするわ"),
    (r"対戦します", "対戦するわ"),
    (r"見ていきます", "見ていくわ"),
    (r"毎日追います", "毎日追っていくわ"),
    (r"振り返ります", "振り返るわ"),
    (r"並べます", "並べるわ"),
    (r"見ます", "見るわ"),
    (r"決まります", "決まるわ"),
    (r"勝ち上がります", "勝ち上がるわ"),
    (r"数えません", "数えないわ"),
    (r"出しません", "出さないわ"),
    (r"はしません", "はしないわ"),
    (r"追いつきました", "追いついたわ"),
    (r"勝ち越しました", "勝ち越したわ"),
    (r"守り切りました", "守り切ったわ"),
    (r"返しました", "返したわ"),
    (r"加えました", "加えたわ"),
    (r"終えました", "終えたわ"),
    (r"挙げました", "挙げたわ"),
    # え段＋「ました」は一段の動詞（縮めました・広げました・決めました）。1語ずつ足さず形で直す（12/11 結果の回が「縮めました」で停止）。
    (r"([えけげせぜてでねへべめれ])ました", r"\1たわ"),
    (r"始まります", "始まるわ"),
    (r"並びます", "並ぶわ"),
    (r"立ちます", "立つわ"),
    (r"がいます", "がいるわ"),
    # 「下にいます」「首位にいます」も直す（11/25 19:00 の回が sanity で止まった）。「思います」は対象外。
    (r"([にでもは])います", r"\1いるわ"),
    (r"(\d人)います", r"\1いるわ"),
    # 置き換え後の文に別の規則が掛からないよう、「だよ」系を「です」系より前に置く（まだです→まだよ→まよ を防ぐ）。
    (r"なんだよ", "なのよ"),
    (r"んだよ", "のよ"),
    (r"ん(?:だよね|だね)", "のね"),
    (r"(?<!ま)だよね|(?<!ま)だね", "ね"),
    (r"(?<!ま)だよ", "よ"),
    (r"なんです(?:ね|よ)?", "なのよ"),
    (r"残留争いです", "残留争いなのよ"),
    (r"なのです(?:ね|よ)?", "なのよ"),
    (r"のです(?:ね|よ)?", "のよ"),
    (r"でした(?:ね|よ)?", "だったわ"),
    (r"ですね", "ね"),
    (r"ですか", "かしら"),
    (r"です(?:よ)?", "よ"),
    (r"しよう(か?)", r"しましょう\1"),
))


def _parts(text):
    """引用を保持し、引用の外だけを検査・修正する。入れ子も扱う。"""
    depth = start = 0
    for i, char in enumerate(text):
        if char == "「":
            if depth == 0:
                yield False, text[start:i]
                start = i
            depth += 1
        elif char == "」" and depth:
            depth -= 1
            if depth == 0:
                yield True, text[start:i + 1]
                start = i + 1
    yield bool(depth), text[start:]


def problems(text):
    chunks = list(_parts(text))
    return [
        match.group()
        for index, (quoted, chunk) in enumerate(chunks)
        if not quoted
        for match in BAD.finditer(chunk)
        if index == len(chunks) - 1 or chunk[match.end():].strip()
    ]


def fix(text):
    chunks = list(_parts(text))
    out = []
    for index, (quoted, chunk) in enumerate(chunks):
        if quoted:
            out.append(chunk)
            continue
        # 引用直前を文末として扱わない。
        suffix = "" if index == len(chunks) - 1 else "「"
        chunk += suffix
        for pattern, replacement in FIX:
            chunk = pattern.sub(replacement, chunk)
        out.append(chunk[:-1] if suffix else chunk)
    return "".join(out)


def _literal_quote(segment):
    """括弧を外して読む形式でも、材料と同一の発言を保つ。"""
    marks = "。！!、."
    body = (segment.get("text") or "").strip().rstrip(marks)
    return any(row.get("read") and not row.get("fact")
               and body == (row.get("said") or "").strip().rstrip(marks)
               for row in (segment.get("meta") or {}).get("quote_rows", []))


def metan_enabled(segments):
    """ソロの雨衣では進行役キーの2を使うため、口調を変えない。"""
    return os.getenv('COLLESPO_SOLO_HOST') != 'ui' or any(
        s.get('speaker') not in (2, '2') or (s.get('meta') or {}).get('duo') for s in segments)


def check(segments):
    for i, segment in enumerate(segments, 1):
        if segment.get("speaker") not in (2, "2") or segment.get("voice_host") == "ui" or _literal_quote(segment):
            continue
        for ending in problems(segment.get("text") or ""):
            yield i, ending


def added(segments, index, text):
    """後から札に足す文を、その札の話し手の口調にそろえる。

    12/21 の今夜の欧州サッカーは、尺の補充が「チェルシーは9位で勝点23です。」を素のまま足し、
    投稿前の点検（めたんの語尾「です」・予告の本文の照合）で止まった。
    """
    segment = segments[index]
    if (segment.get("speaker") in (2, "2") and segment.get("voice_host") != "ui"
            and not _literal_quote(segment) and metan_enabled(segments)):
        return fix(text)
    return text


def revise(segments):
    for segment in segments:
        if segment.get("speaker") in (2, "2") and segment.get("text") and not _literal_quote(segment):
            revised = fix(segment["text"])
            units = segment.get("caption_units")
            if units and revised != segment["text"]:
                new_units = [fix(unit) for unit in units]
                if "".join(new_units) != revised:
                    continue
                segment["caption_units"] = new_units
            segment["text"] = revised
