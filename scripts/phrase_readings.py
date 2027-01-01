"""文脈で読みが変わる「上で」「3A」「圏内に入れる」を、表示文を変えずに音声だけ直す。"""
import re
import unicodedata

# 動詞の連体形・完了形と「する上で」。物理的な「机の上で」は変えない。
ACTION_UE = re.compile(r'([ぁ-んァ-ヶ一-龯々]+(?:する|した|る|た|う|く|ぐ|す|つ|ぬ|ぶ|む))上で')


# VOICEVOX は「3A」をサンアンペア、「5W」をゴワットと読む（12/23 本人の指摘）。成績や階級の1文字なので、字の名前で読ませる。
UNIT_LETTER = re.compile(r'(?<![0-9０-９A-Za-zＡ-Ｚａ-ｚ.．])([0-9０-９]+)([AVWＡＶＷ])(?![A-Za-zＡ-Ｚａ-ｚ0-9０-９])')
LETTER = dict(A='エー', V='ブイ', W='ダブリュー')
FARM = {'1': 'ワン', '2': 'ツー', '3': 'スリー'}

# 「圏内に入れる」は「入ることができる」。VOICEVOX は「いれる」と読む（12/23 本人の指摘）。
# 平仮名や片仮名では「は／いれる」と切れるので「這入れる」で渡す。「入れば・入れて・入れ替わる」は変えない。
CAN_ENTER = re.compile(r'((?:圏内?|以内|上位|[0-9０-９一二三四五六七八九十]+位|トップ[0-9０-９]+|プレーオフ|トーナメント|ポストシーズン)に(?:は|も)?)入れ(?=る|な|ず|そう|ま[すせ]|た)')


# 「いちばん上は」を VOICEVOX は「いちばんじょうは」と読む（12/25 長編の見本で見つけた）。「一番上手い」は変えない。
TOP_UE = re.compile(r'(いちばん|一番)上(?=が(?![らりるれろっ])|[はのにでとをもへだなよ、。！？]|から|まで|$)')


# 割合の「3割4分7厘」は「ぶ」、勝敗の「1勝1分2敗」は「引き分け」。VOICEVOX はどちらも時間の「ふん・ぷん」で読む
# （12/29 長編6本の聴き取りで見つけ、読みの記録で確かめた）。
# 「よんぶ」と平仮名にすると「われよん・ぶ」と切れる。「4ぶ」は1〜4割の72通りすべて正しく読めた（12/30）。
D = '0-9０-９'
WARI_BU = re.compile(rf'(割)([{D}])分(?!の)')
DRAW = re.compile(rf'([{D}]+勝)([{D}]+)分(?=[{D}]+敗|(?:け)?(?:[、。のでだよねとにはが）)]|$))け?')


# 「あせって同じ所を」のように前の言葉によって「どうじしょ」と読む（12/31 長編の本番の読みで見つけた）。
SAME_PLACE = re.compile(r'同じ所(?![一-龯々])')  # 所在地・所要時間・所属などの熟語は変えない


def unit_letter(match):
    number, letter = (unicodedata.normalize('NFKC', part) for part in match.groups())
    return (FARM.get(number, number) if letter == 'A' else number) + LETTER[letter]


def apply(text, dictionary):
    if dictionary:
        pattern = re.compile('|'.join(re.escape(k) for k in sorted(dictionary, key=len, reverse=True)))
        text = pattern.sub(lambda match: dictionary[match[0]], text)
    text = UNIT_LETTER.sub(unit_letter, text)
    text = CAN_ENTER.sub(lambda match: match[1] + '這入れ', text)
    text = WARI_BU.sub(lambda match: match[1] + match[2] + 'ぶ', text)
    text = DRAW.sub(lambda match: match[1] + match[2] + '引き分け', text)
    text = SAME_PLACE.sub('同じところ', text)
    text = TOP_UE.sub(lambda match: match[1] + 'うえ', text)
    return ACTION_UE.sub(lambda match: match[1] + 'うえで', text)


def unresolved(text):
    """同じ種類の未処理を試験・監査から調べる。"""
    return [match[0] for rule in (ACTION_UE, UNIT_LETTER, CAN_ENTER, TOP_UE, WARI_BU, DRAW, SAME_PLACE) for match in rule.finditer(text)]
