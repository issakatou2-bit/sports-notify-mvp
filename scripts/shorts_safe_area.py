"""1080×1920 のショートに使う文字・顔の安全域。"""

SAFE_TOP = 160
SAFE_RIGHT = 930
SAFE_BOTTOM = 1440
# 12/30 本人「めたずんのクレジットは真下まで持っていってもいい」「めたずんももっと下に下げつつ、タイトルに被る部分を胴体に」。
# チャンネル名・題の文字は約1700より下。右下の二人の顔と投稿者メモはその手前まで、クレジットは画面の下端まで使う。
CORNER_FACE_BOTTOM = 1570
MEMO_BOTTOM = 1580
FRAME_BOTTOM = 1920


def outside(box, limit=SAFE_BOTTOM):
    left, top, right, bottom = box
    return not (0 <= left <= right <= SAFE_RIGHT and SAFE_TOP <= top <= bottom <= limit)


def bottom_limit(entry):
    """題の手前まで下げてよい物（右下の二人の顔・投稿者メモ）と、下端に置くクレジットだけ下限を変える。"""
    role = entry.get("role")
    if role == "face" and entry.get("corner_face"):
        return CORNER_FACE_BOTTOM
    if role == "memo":
        return MEMO_BOTTOM
    return FRAME_BOTTOM if role == "source" and entry.get("floor_credit") else SAFE_BOTTOM


def problems(layout):
    return [
        dict(outside_shorts_safe_area=entry)
        for entry in layout
        if (entry.get("text") or entry["role"] in {"caption", "source", "face", "card", "badge"})
        and outside(entry["box"], bottom_limit(entry))
    ]
