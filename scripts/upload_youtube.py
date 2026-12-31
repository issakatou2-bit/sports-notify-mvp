"""
生成した動画をYouTubeへアップロードする。

認証:
  APIキーではなくOAuthを使う(投稿には本人の許可が必要なため)。
  事前に get_youtube_token.py で取得した以下をGitHub Secretsに登録しておく。
    YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN

公開設定について:
  既定では「限定公開(unlisted)」でアップロードする。
  URLを知っている人だけが見られる状態で、検索にも出ない。
  最初の数本は内容を確認してから手動で公開に切り替える方が安全なため。
  自動で公開したくなったら --privacy public を指定する。

使い方:
  python3 scripts/upload_youtube.py --video build/video/collespo_short.mp4
"""

import content_hashtags as ht
import argparse
import json
import os
import pathlib
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import post_common  # noqa: E402
import solo_host
import upload_gate
from longform_links import replace_longform_link  # noqa: E402
import race_words as _rw  # noqa: E402
from morning_recap import jst_label as _jst_label  # noqa: E402

try:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
except ImportError:
    print("[warn] Google APIライブラリが無いためアップロードをスキップします")
    print("       pip install google-api-python-client google-auth")
    sys.exit(0)

TOKEN_URI = "https://oauth2.googleapis.com/token"
# 記録のために置いてある。更新要求には渡さない(理由は下のコメント)。
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube"]
# MLB / 野球 のカテゴリ。17 = Sports
CATEGORY_SPORTS = "17"


# 資産動画のトピックごとのメタ情報。
# 日次・週次と違って中身が日付に依存しないため、検索から長く拾われることを
# 狙って、タイトルと説明文を固定で持つ。
ASSET_META = {
    "mlb_abbr": {
        "title": "LAD・NYY・CWSってどこの球団？｜MLB30球団の略称を地区ごとに #Shorts",
        "lead": [
            "野球中継のスコアボードや速報では、球団名がアルファベットの略称で"
            "表示されます。この動画では、MLB30球団の略称を地区ごとに整理して"
            "紹介します。",
            "",
            "ア・リーグ東地区 / 中地区 / 西地区",
            "ナ・リーグ東地区 / 中地区 / 西地区",
            "",
            "略称が読めるようになると、中継の情報がそのまま頭に入ってきます。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球初心者", "球団略称",
                 "MLB入門", "コレスポ"],
    },
    "mlb_venue": {
        "title": "MLBの球場はなぜこんなに違う？｜点が入る球場・入らない球場 #Shorts",
        "lead": [
            "同じ野球でも、球場によって試合の性格はまったく変わります。"
            "標高、風向き、フェンスの形。MLBを代表する球場の特徴を紹介します。",
            "",
            "クアーズ・フィールド / フェンウェイ・パーク / リグレー・フィールド",
            "オラクル・パーク / ヤンキー・スタジアム ほか",
            "",
            "球場の癖が分かると、点の入り方の理由が見えてきます。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球初心者", "球場",
                 "MLB入門", "コレスポ"],
    },
    "mlb_rivalry": {
        "title": "ヤンキースvsレッドソックスはなぜ因縁？｜MLB伝統の一戦の由来 #Shorts",
        "lead": [
            "MLBには、勝ち負け以上の意味を持つカードがあります。"
            "なぜ因縁の対決と呼ばれるのか、その由来を紹介します。",
            "",
            "ヤンキース vs レッドソックス / ドジャース vs ジャイアンツ",
            "カブス vs カージナルス / サブウェイ・シリーズ ほか",
            "",
            "背景が分かると、ただの1試合が特別な1試合に見えてきます。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球初心者", "ライバル",
                 "MLB入門", "コレスポ"],
    },
    "mlb_stats": {
        "title": "OPSとは？防御率・WHIPの見方｜野球の成績の数字がわかる #Shorts",
        "lead": [
            "中継やネットで見かける成績の数字。よく出てくるものだけ、"
            "意味と「どこからが凄いのか」の目安をまとめました。",
            "",
            "OPS / 打率 / 防御率(ERA) / WHIP / 打点(RBI) / 奪三振",
            "",
            "数字が読めると、試合の見え方が変わります。",
        ],
        "tags": ["MLB", "野球", "野球初心者", "OPS", "防御率", "野球用語",
                 "MLB入門", "コレスポ"],
    },
    "mlb_terms": {
        "title": "ゲーム差・ワイルドカードとは？｜MLB順位表の読み方 #Shorts",
        "lead": [
            "順位表に並ぶ言葉が分かると、その日の試合がどれくらい重いのかが"
            "見えてきます。",
            "",
            "ゲーム差 / 地区首位 / ワイルドカード / 直近10試合 /"
            " インターリーグ / 同地区対決",
            "",
            "コレスポでは毎日、この観点から注目試合を選んでいます。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球初心者", "順位表",
                 "ワイルドカード", "MLB入門", "コレスポ"],
    },
    "mlb_league": {
        "title": "MLBの30球団はどう分かれてる？｜2リーグ6地区の仕組み #Shorts",
        "lead": [
            "MLBは30球団。2つのリーグと6つの地区に分かれています。"
            "この構造が分かると、順位表が一気に読めるようになります。",
            "",
            "ア・リーグ / ナ・リーグ / 東・中・西の6地区 /"
            " 162試合 / ポストシーズン",
            "",
            "まずここから知ると、あとが早いです。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球初心者", "地区",
                 "MLB入門", "コレスポ"],
    },
    # 1球場ずつの深掘り。検索されるのは球場名なので、タイトルの先頭に置く
    "venue_coors": {
        "title": "クアーズ・フィールドはなぜ点が入る？｜標高1600mのMLB球場 #Shorts",
        "lead": [
            "コロラド州デンバー、ロッキーズの本拠地。"
            "MLBで最も打者有利とされる球場です。なぜそうなるのかを紹介します。",
            "",
            "標高およそ1600メートル / 広い外野 / 試合球の湿度管理 / 1995年開場",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "球場", "クアーズフィールド",
                 "ロッキーズ", "コレスポ"],
    },
    "venue_fenway": {
        "title": "グリーンモンスターとは？｜フェンウェイ・パークの高さ11mの壁 #Shorts",
        "lead": [
            "マサチューセッツ州ボストン、レッドソックスの本拠地。"
            "現役では最も古く、形もMLBで一番いびつな球場です。",
            "",
            "1912年開場 / グリーンモンスター / 近い左翼 / 収容およそ3万7千人",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "球場", "フェンウェイパーク",
                 "レッドソックス", "コレスポ"],
    },
    "venue_wrigley": {
        "title": "リグレー・フィールドはなぜ風で変わる？｜カブスの本拠地 #Shorts",
        "lead": [
            "イリノイ州シカゴ、カブスの本拠地。"
            "その日の風向きで、球場の性格そのものが変わります。",
            "",
            "1914年開場 / 湖からの風 / 外野フェンスのツタ / 照明は1988年から",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "球場", "リグレーフィールド",
                 "カブス", "コレスポ"],
    },
    "venue_oracle": {
        "title": "オラクル・パークはなぜ本塁打が出にくい？｜ジャイアンツの本拠地 #Shorts",
        "lead": [
            "カリフォルニア州サンフランシスコ、ジャイアンツの本拠地。"
            "海に面した、MLBでも指折りの投手有利な球場です。",
            "",
            "右翼の後ろは湾 / 深い右中間 / 海風 / 2000年開場",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "球場", "オラクルパーク",
                 "ジャイアンツ", "コレスポ"],
    },
    "venue_yankee": {
        "title": "ヤンキー・スタジアムはなぜ左打者有利？｜浅い右翼の理由 #Shorts",
        "lead": [
            "ニューヨーク州ニューヨーク、ヤンキースの本拠地。"
            "左打者にとって、MLBでも指折りに本塁打が出やすい球場です。",
            "",
            "浅い右翼 / 深い左中間 / 2009年開場 / 収容およそ4万7千人",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "球場", "ヤンキースタジアム",
                 "ヤンキース", "コレスポ"],
    },
    "jp_players": {
        "title": "MLBの日本人選手は今何人？｜2026年シーズン 全員まとめ #Shorts",
        "lead": [
            "2026年シーズン、メジャーリーグでプレーする日本人選手を"
            "投手と野手に分けて紹介します。",
            "",
            "大谷翔平 / 山本由伸 / 佐々木朗希 / 鈴木誠也 / 吉田正尚",
            "今永昇太 / 千賀滉大 / 菊池雄星 / 村上宗隆 / 岡本和真 ほか",
        ],
        "tags": ["MLB", "メジャーリーグ", "日本人選手", "大谷翔平", "山本由伸",
                 "佐々木朗希", "野球", "コレスポ"],
    },
    "mlb_watch": {
        "title": "MLBは日本でどこで見られる？｜中継・時間帯・試合数 #Shorts",
        "lead": [
            "メジャーリーグを日本で見る方法と、試合が行われる時間帯をまとめました。",
            "",
            "試合は日本時間の朝から昼 / 3月末〜9月末で162試合 /"
            " SPOTV NOW・NHK・Prime Video など",
            "",
            "毎日15試合前後あるので、どれを見るかの手がかりも紹介します。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球中継", "MLB中継",
                 "野球初心者", "コレスポ"],
    },
    "mlb_postseason": {
        "title": "MLBのポストシーズンはどう決まる？｜ワイルドカードから世界一まで #Shorts",
        "lead": [
            "レギュラーシーズンのあと、どうやって世界一が決まるのか。"
            "MLBのポストシーズンの仕組みを順に紹介します。",
            "",
            "進出は12球団 / 地区優勝6枠 + ワイルドカード6枠 /"
            " 地区シリーズ / リーグ優勝決定シリーズ / ワールドシリーズ",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "ポストシーズン",
                 "ワイルドカード", "ワールドシリーズ", "コレスポ"],
    },
    "npb_diff": {
        "title": "【MLB】日本のプロ野球と何が違う？｜球団数・試合数・DH・移動 #Shorts",
        "lead": [
            "同じ野球でも、メジャーリーグと日本のプロ野球では仕組みがかなり違います。"
            "主な違いをまとめました。",
            "",
            "30球団162試合 vs 12球団143試合 / 2リーグ6地区 vs 2リーグ",
            "3時間の時差を挟む遠征 / 指名打者の扱い / ポストシーズンの形",
            "",
            "違いが分かると、MLBの見え方が変わります。",
        ],
        "tags": ["MLB", "メジャーリーグ", "NPB", "プロ野球", "野球",
                 "野球初心者", "コレスポ"],
    },
    "mlb_advanced": {
        "title": "【MLB】OPSの次に覚えるなら｜OPS+・wRC+・WAR・FIPの意味 #Shorts",
        "lead": [
            "打率や防御率の先に、現地の中継や記事でよく出てくる指標があります。"
            "意味だけ押さえておくと、話が追えます。",
            "",
            "OPS+ / wRC+ / WAR / FIP / 打球速度と角度",
            "",
            "どれも「100が平均」「何勝ぶん」といった、"
            "比べるための物差しとして作られた数字です。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "セイバーメトリクス",
                 "WAR", "野球初心者", "コレスポ"],
    },
    "mlb_pitch": {
        "title": "【野球】今の球、何が違う？｜球種の見分け方 #Shorts",
        "lead": [
            "中継で球種が表示されても、違いが分からないと素通りしてしまいます。"
            "よく出てくるものだけまとめました。",
            "",
            "フォーシーム / シンカー / スライダー / カーブ / チェンジアップ / スプリッター",
            "",
            "球種が分かると、投手と打者の駆け引きが見えてきます。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "球種", "変化球",
                 "野球初心者", "コレスポ"],
    },
    "soccer_leagues": {
        "title": "【サッカー】欧州5大リーグ、何が違う？｜プレミア・ラリーガ・セリエA #Shorts",
        "lead": [
            "欧州サッカーは国ごとにリーグがあり、"
            "中でも規模の大きい5つが5大リーグと呼ばれます。",
            "",
            "プレミアリーグ / ラ・リーガ / セリエA / ブンデスリーガ / リーグ・アン",
            "そしてチャンピオンズリーグ",
            "",
            "違いが分かると、どの試合を見るか決めやすくなります。",
        ],
        "tags": ["サッカー", "欧州サッカー", "プレミアリーグ", "ラリーガ",
                 "セリエA", "サッカー初心者", "コレスポ"],
    },
    "soccer_jp": {
        "title": "【サッカー】欧州でプレーする日本人選手まとめ｜所属クラブ一覧 #Shorts",
        "lead": [
            "いま欧州のクラブに所属している日本人選手を、まとめて紹介します。"
            "名前と所属を知っておくと、どの試合を見るか決めやすくなります。",
            "",
            "所属クラブは移籍市場で変わります。"
            "この動画は作成時点の情報です。",
        ],
        "tags": ["サッカー", "欧州サッカー", "日本人選手", "海外組",
                 "プレミアリーグ", "サッカー初心者", "コレスポ"],
    },
    "soccer_terms": {
        "title": "【サッカー】xG って何の数字？｜期待ゴール・ポゼッションの見方 #Shorts",
        "lead": [
            "中継や記事でよく出てくる数字を、意味だけ押さえておきましょう。"
            "分かると、スコア以外の見どころが増えます。",
            "",
            "xG（期待ゴール）/ xA / ポゼッション率 / PPDA / クリーンシート",
            "",
            "どれも「どれくらい良い形を作れていたか」を測るための数字です。",
        ],
        "tags": ["サッカー", "欧州サッカー", "xG", "期待ゴール",
                 "サッカー初心者", "コレスポ"],
    },
    "soccer_opening": {
        "title": "【サッカー】欧州リーグはいつ開幕？｜序盤の注目カードまとめ #Shorts",
        "lead": [
            "欧州の各リーグの開幕日と、序盤に見ておきたいカードをまとめました。",
            "",
            "注目カードは、昨シーズンの最終順位と"
            "日本人選手の所属クラブから機械的に選んでいます。",
            "試合時刻はすべて日本時間です。",
            "",
            "日程は変更されることがあります。"
            "正式な情報は各リーグの公式発表をご確認ください。",
        ],
        "tags": ["サッカー", "欧州サッカー", "開幕", "プレミアリーグ",
                 "ラリーガ", "セリエA", "ブンデスリーガ", "コレスポ"],
    },
    "soccer_last_season": {
        "title": "【サッカー】昨シーズンの欧州5大リーグ｜優勝クラブと上位まとめ #Shorts",
        "lead": [
            "今シーズンを見る前に、昨シーズンがどう終わったかを押さえておきましょう。"
            "序盤の力関係を読む手掛かりになります。",
            "",
            "順位・勝ち点・勝敗はすべて公開データそのままです。",
        ],
        "tags": ["サッカー", "欧州サッカー", "プレミアリーグ", "ラリーガ",
                 "セリエA", "ブンデスリーガ", "リーグアン", "コレスポ"],
    },
    "collespo_guide": {
        "title": "MLBの注目試合を毎日19時に｜コレスポの使い方 #Shorts",
        "lead": [
            "コレスポは、その日の注目試合を「なぜ注目なのか」の理由つきで"
            "毎日19時にお届けするサービスです。",
            "",
            "・毎日19時の通知（MLB / サッカー 別々に登録できます）",
            "・日本人選手の出場、順位争い、連勝記録、球場の癖から自動で選出",
            "・取り上げた試合は日付ごとに残り、結果まで追記されます",
            "・日本人選手ごとのページ、用語集、球団クイズ",
            "",
            "登録は無料。collespo.com を開いて通知を有効にするだけです。",
            "アプリのインストールは要りません。",
        ],
        "tags": ["MLB", "メジャーリーグ", "野球", "野球初心者", "野球速報",
                 "MLB入門", "コレスポ"],
    },
    "mlb_position": {
        "title": "野球のSS・DHとは？｜スタメン表の守備位置の略号 #Shorts",
        "lead": [
            "スタメン表や速報では、守備位置も略号で書かれます。"
            "9つの位置を順に見ていきましょう。",
            "",
            "P / C / 1B / 2B / 3B / SS / LF / CF / RF / DH",
            "",
            "略号が読めると、速報がそのまま頭に入ってきます。",
        ],
        "tags": ["MLB", "野球", "野球初心者", "守備位置", "野球用語",
                 "MLB入門", "コレスポ"],
    },
}


# 毎日出しているものの一覧。説明文の下部に置く。
#
# 「毎日19時ごろ、その日の注目試合を」とだけ書いていたが、いまは5本ある。
# 時刻を1つ挙げるより、毎日何が届くのかを並べる方が登録の理由になる。
# 時刻を書かないのは、増減や入れ替えのたびに全動画の説明文が
# 過去のものまで嘘になるため。
DAILY_LINEUP_LINES = [
    "コレスポは毎日、次を自動でお届けしています。",
    "",
    *post_common.lineup_lines(),
]


def daily_lineup_lines():
    if not post_common.mlb_offseason():
        return DAILY_LINEUP_LINES
    return ["コレスポでは、次の内容をお届けしています。", "", *post_common.lineup_lines()]


def generated_topic(topic: str) -> dict:
    """自動で作ったトピックの材料。無ければ空。"""
    import generated_topics as gt
    return gt.get(topic)


def asset_meta_from_spec(spec: dict) -> dict:
    """
    自動で作ったトピックのタイトルと説明文。

    手書きの24本は1本ずつ文面を用意してあるが、球場のぶんは
    公式APIから機械的に増える。文面まで手で書いていたら結局
    毎日は続かないので、材料からそのまま組む。
    書いてあるのは全部 venue_topics.json にある数字と語だけ。
    """
    if spec.get('mlb_term'):
        return __import__('mlb_terms').metadata(spec)
    label = spec.get("label", "")
    hook = spec.get("hook", "")
    where = spec.get("where", "")
    items = spec.get("items") or []
    import offseason_public
    if offseason_public.applies(spec):
        return offseason_public.metadata(spec)
    # シーズンまとめ（season_topics.py）は題を材料の側で決めている。
    # 球場の言い方（「○○の本拠地」「（所在地）を」）は合わない。
    if spec.get("title"):
        lead = [spec.get("intro") or "", ""]
        lead += [f"・{head}　{body}" for head, body in items]
        lead += [f"・{j['name']}　{j['line']}"
                 for j in (spec.get("japanese") or [])]
        src = spec.get("source") or {}
        if not isinstance(src, dict):
            src = {}  # 出典が文字だけの話題（記者の引用ではない）
        if spec.get("ws"):
            lead += ["", "数字はMLB公式の過去のワールドシリーズの結果と、今季の順位表・日程です。"]
        elif spec.get("odds"):
            lead += ["", "過去の数は、MLB公式の試合結果（1995年から昨季までの地区シリーズ）を集計したものです。予想ではありません。"]
        elif spec.get("momentum"):
            lead += ["", "数字はMLB公式の試合の成績表と順位表（レギュラーシーズン）です。"]
        elif spec.get("game") or spec.get("spotlight"):
            lead += ["", "数字はMLB公式の試合経過・成績表・計測（Statcast）です。"]
        elif spec.get("story"):
            lead += ["", "数字はMLB公式の試合の成績表をシリーズで集計したものです。"]
        else:
            lead += ["", "数字はMLB公式（レギュラーシーズン）です。"]
        # 引用は出典を必ず書く（記者・媒体・投稿）。訳はコレスポによるもの。
        if src.get("author"):
            lead += [f"引用: {src['author']}" + (f"（{src['outlet']}）" if src.get("outlet") else "")
                     + "の投稿（日本語訳はコレスポ）", src.get("url") or "",
                     f"原文: {src.get('text') or ''}"[:300]]
        voice = spec.get("voice") or {}
        if voice.get("url"):
            lead += ["引用: MLB公式ハイライトのコメント欄（日本語訳はコレスポ）", voice["url"],
                     f"原文: {voice.get('text') or ''}"[:300]]
        headline = spec.get("headline") or {}
        if headline.get("url"):
            lead += ["引用: MLB.comの試合総括の見出し（日本語訳はコレスポ）", headline["url"],
                     f"原文: {headline.get('text') or ''}"[:300]]
        who = (spec.get("jp") or "").strip()
        names = [j["name"] for j in (spec.get("japanese") or [])]
        return {"title": spec["title"], "lead": lead,
                "tags": ["MLB", "メジャーリーグ", "野球", label,
                         "シーズンまとめ", "コレスポ"]
                        + ([who] if who else []) + names[:3]}
    lead = [f"{label}（{where}）を、MLB公式データの数字で見ていきます。", ""]
    lead += [f"・{head}　{body}" for head, body in items]
    # 日本人選手の本拠地なら、名前を題の先頭に置く。
    #
    # 球場の回は28日で4本・平均2再生。ただし開いた人は52%まで見ている。
    # 中身ではなく「エンゼル・スタジアム｜1966年開場」という題が
    # 開く理由になっていない。同じ期間、題に日本人選手の名前がある動画は
    # 平均392再生（無い動画は164再生）だった。
    # **その球場が本拠地なのは事実なので、盛っていない。**
    who = (spec.get("jp") or "").strip()
    title = (f"【MLB】{who}の本拠地｜{label} {hook} #Shorts" if who
             else f"【MLB】{label}｜{hook} #Shorts")
    return {
        "title": title,
        "lead": lead,
        "tags": ["MLB", "メジャーリーグ", "野球", label,
                 "MLB入門", "コレスポ"] + [x for x in who.split("・") if x],
    }


def related_lines(kind: str, limit: int = 3,
                  path: str = "data/published_videos.json") -> list:
    """
    同じ枠の、少し前の回へのリンク。無ければ空。

    なぜ要るのか:
      実測では、公開から14日を過ぎた動画は1本も再生されていない。
      Shortsフィードは97%を占めるが、そこに載るのは新しいものだけで、
      古い回に辿り着く道が検索(2.3%)しか無かった。

      フィードから来た人は説明欄を開かないので、これが効くのは
      検索から来た人だけ。ただしその層は平均102秒見ている
      (フィード経由は21秒)ので、次の1本へ渡す価値がある。
    """
    try:
        rec = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    days = rec.get(kind) or {}
    out, seen = [], set()
    for day in sorted(days, reverse=True):
        if len(out) >= limit:
            break
        e = days[day]
        vid = e.get("video_id")
        # 同じ動画が2日ぶん記録されていることがある(作り直した回など)。
        # 同じリンクが並ぶと、記録が壊れているように見える。
        if not (e.get("url") and e.get("title")) or vid in seen:
            continue
        seen.add(vid)
        out.append(f"・{e['title'][:52]}" + '\n' + f"  {e['url']}")
    if not out:
        return []
    return ["", "この枠の前回まで", ""] + out


def _fit_tags(tags: list, limit: int = 460) -> list:
    """500文字の枠に収まるところまで、前から詰める。"""
    out, total = [], 0
    for x in tags:
        if not x or x in out:
            continue
        # 空白を含むタグは引用符でくくられ、2文字ぶん余計に数えられる
        cost = len(x) + 1 + (2 if " " in x else 0)
        if total + cost > limit:
            break
        out.append(x)
        total += cost
    return out


def subject_tags(kind: str, morning_mode: str, games: list,
                 morning_players: list, profile_path: str,
                 buzz_path: str) -> list:
    """
    その動画が扱っている固有名詞。検索で当たるのはここ。

    表記を1つに決めない。同じ選手を、英語のフルネーム・姓・愛称・
    カタカナで探す人がいる。実際の検索語には「今永昇太」も
    「mlb順位表」も混ざっていて、揃っていない。
    """
    out = []

    def add(*xs):
        for x in xs:
            x = (x or "").strip()
            if x and x not in out:
                out.append(x)

    if kind == "morning" and morning_mode == "player":
        prof = load_profile(profile_path)
        name = prof.get("name") or ""
        add(name)
        if " " in name:
            add(name.split()[-1])
        add((prof.get("bio") or {}).get("nickname"))
        # カタカナの姓。VOICEVOX用に持っている読みをそのまま使う。
        try:
            import generate_narration as gn
            kana = gn.speech_name(name).replace("、", "")
            if kana != name:
                add(kana)
        except Exception:  # noqa: BLE001
            pass
        add(prof.get("team"))

        return out   # 1人の回。今日の試合のチームは関係が無い

    if kind == "morning" and morning_mode == "postseason":
        # 扱っているのは進出争い。明日の試合の球団名は関係が無い。
        ps = _postseason_data()
        for c in (ps.get("changes") or [])[:3]:
            add(c.get("name"))
        for lid, r in (ps.get("leagues") or {}).items():
            for x in (r.get("leaders") or [])[:2]:
                add(x.get("name"))
        add("ポストシーズン", "進出争い", "マジックナンバー", "ワイルドカード")
        return out

    if kind == "longform" or (kind == "morning"
                              and morning_mode in ("voices", "local")):
        # 扱っているのは、その1試合のコメント欄。
        # 明日の注目試合の球団名を並べても当たらない。
        # 長編の説明文には「明日の注目試合」が丸ごと入っていて、
        # タグも同じ間違いをしていた。
        top = buzz_top(buzz_path) or {}
        for part in (top.get("matchup_jp") or "").split(" vs "):
            add(part)
        for c in (top.get("result") or {}).get("star_name", ""), :
            add(c)
        return out

    if kind == "morning":
        # 成績/報道を明日のカードの名簿で埋めない。
        if morning_mode == "players":
            for player in morning_players or []:
                add(player.get("name"))
        return out

    # 明日の注目試合と、週間まとめ。ここは並べた試合そのものが中身。
    for g in games[:3]:
        add(g.get("home_team_name"), g.get("away_team_name"))
    return out


def build_asset_metadata(topic: str, narration=None) -> dict:
    import offseason_public
    off_spec = generated_topic(topic) if topic.startswith('offseason_') else {}
    meta = ASSET_META.get(topic)
    if topic in {"collespo_guide", "mlb_watch", "mlb_terms"} and meta:
        meta = __import__("offseason_text").guide(meta)
    if not meta:
        spec = generated_topic(topic)
        if spec:
            meta = asset_meta_from_spec(spec)
    if not meta:
        raise ValueError(f"ASSET_META に未登録のトピックです: {topic}")
    meta = __import__("asset_policy").season_title(topic, meta)

    lines = list(meta["lead"]) + [
        "",
        ht.display(ht.select(meta["title"] + "\n" + "\n".join(meta["lead"]),
                             'youtube', subjects=meta["tags"], shorts=True)),
        "",
        *daily_lineup_lines(),
        "",
        *OTHER_CHANNEL_LINES,
        "",
        "―――",
        "音声: VOICEVOX:ずんだもん / 四国めたん",
    ]
    if offseason_public.applies(off_spec):
        lines = [line.replace('ポッドキャスト(同じ内容を音声で)',
                              'ポッドキャスト(シーズン中の試合予告)') for line in lines]
        if narration is None:
            import generate_asset_video as asset_video
            narration = asset_video.build_narration(topic)
        lines[-1] = '音声: ' + offseason_public.voice_credit(narration)
    elif solo_host.selected() == 'ui':
        import generate_asset_video as asset_video
        if (asset_video.LIST_TOPICS.get(topic) or {}).get('style') == 'v3':
            segments = asset_video.build_narration(topic)['segments']
            for segment in segments:
                segment.setdefault('speaker', 2)
            lines = solo_host.credit('\n'.join(lines), segments).splitlines()
    return {
        "snippet": {
            "title": __import__('video_titles').public_title(meta["title"]),
            "description": __import__('video_titles').description_head("\n".join(lines))[:5000],
            "tags": meta["tags"][:15],
            "categoryId": CATEGORY_SPORTS,
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        }
    }


# 投稿済みの資産動画を記録するファイル。リポジトリへコミットするので、
# 次の実行から「まだ出していないものだけ」を選べる。
PUBLISHED_PATH = "data/published_assets.json"


def load_published(path: str = PUBLISHED_PATH) -> dict:
    p = pathlib.Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("assets") or {}
    except (json.JSONDecodeError, OSError):
        return {}


def record_published(topic: str, video_id: str, privacy: str,
                     path: str = PUBLISHED_PATH, experiment: dict | None = None) -> None:
    """
    投稿できたトピックを控える。

    同じ資産動画を二重に投稿すると、チャンネルに重複が並ぶだけでなく
    APIの割り当ても無駄になる。実行のたびに手で覚えておく前提にすると
    いつか必ず間違えるので、記録をリポジトリに残して機械的に判断する。
    """
    from datetime import datetime, timezone

    p = pathlib.Path(path)
    data = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
    assets = data.get("assets") or {}
    assets[topic] = {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "privacy": privacy,
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    if experiment:
        assets[topic].update(experiment)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"assets": assets}, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    from publication_writer import mirror_documents, root_for
    mirror_documents({'published_assets': {'assets': {topic: assets[topic]}}}, root=root_for(p))
    print(f"[info] 投稿済みとして記録しました: {topic} -> {path}")


# 日付ものの動画(日次・16時・週次)の投稿記録。
# 資産動画と違ってトピックではなく日付で引くので、別ファイルに分ける。
VIDEOS_PATH = "data/published_videos.json"


def record_kind(kind: str, morning_mode: str = "players",
                sport: str = "mlb") -> str:
    """
    記録上の区分。同じ日に同じ kind が複数上がるものを見分ける。

      17:00の2本 … morning / morning_player
      18:00の2本 … morning_voices / morning_press
      19:00の2本 … daily / daily_soccer

    投稿前の重複判定と投稿後の記録が、必ず同じ名前を使うようにここへ寄せる。
    別々に組み立てていると、片方だけ直したときに黙ってすれ違う。
    """
    if kind == "morning" and morning_mode != "players":
        return f"{kind}_{morning_mode}"
    if kind == "daily" and sport != "mlb":
        return f"{kind}_{sport}"
    return kind


# 日付で引ける枠。**ここに無い kind は、二重投稿の守りが効かない。**
# 資産動画(asset)だけは日付ではなく話題で引くので、別の分岐が受け持つ。
# --kind の選択肢と食い違っていないかは test_consistency が見る。
DATED_KINDS = ("daily", "morning", "longform", "weekly", "verdict",
               "soccer_race", "soccer_leaders", "soccer_week", "soccer_results", "soccer_voices", "soccer_national_topic", "soccer_analysis_topic", "soccer_club_topic", "mlb_market_topic", "soccer_national", "player_story", "soccer_weekly", "soccer_national_long", "soccer_stake", "soccer_cup_long", "mlb_market_long", "long_highlight", "story_long", "soccer_player_long")


def published_video(kind: str, date_key: str,
                    path: str = VIDEOS_PATH) -> dict:
    """その区分・その日が既に投稿済みなら記録を返す。無ければ空。"""
    p = pathlib.Path(path)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    entry = (data.get(kind) or {}).get(date_key) or {}
    import backfill_records
    return entry if backfill_records.matches_kind(kind, entry) else {}


def material_date_key(kind: str, sport: str, games: dict, explicit: str | None = None,
                      recap: dict | None = None) -> str:
    """夕方枠は日本の公開日、サッカーは各材料の日付で照合する。"""
    from datetime import datetime, timedelta, timezone
    expected = None
    if kind == 'morning':
        from publication_clock import edition_day
        source = (recap or {}).get('date_jst') or _jst_label((recap or {}).get('date', ''))
        expected = edition_day(explicit or source)
    elif kind == 'soccer_weekly':
        expected = games['key']
        __import__('soccer_weekly_long').week_window(expected)
    elif kind in ('story_long', 'soccer_player_long'):
        expected = games['day']
    elif kind == 'soccer_national':
        expected = __import__('soccer_national').instant(games['as_of']).astimezone(timezone(timedelta(hours=9))).date().isoformat()
    elif kind == 'soccer_results':
        expected = games['date_jst']
    elif record_kind(kind, sport=sport) == 'daily_soccer':
        at = datetime.fromisoformat(games['generated_at'].replace('Z', '+00:00'))
        if at.tzinfo is None:
            raise ValueError('サッカー材料の取得日時にタイムゾーンがありません')
        expected = at.astimezone(timezone(timedelta(hours=9))).date().isoformat()
    if expected:
        datetime.strptime(expected, '%Y-%m-%d')
        if explicit and explicit != expected:
            raise ValueError('動画の日付とサッカー材料の日付が一致しません')
    return explicit or expected or datetime.now(timezone.utc).date().isoformat()


def resolve_publish_at(spec: str | None) -> str | None:
    """
    "17:30" のようなJST時刻を、YouTubeに渡すUTC文字列に直す。

    公開時刻をぴったりにするための仕組み。GitHubのscheduleは2〜4時間
    遅れるため(実測)、時刻をこちらで守ろうとすると外部cronを本数分だけ
    立てることになる。代わりに1回の実行でまとめて作り、公開の時刻だけ
    YouTubeに預ける。

    過ぎた時刻を渡すとAPIが弾く。予約に失敗して非公開のまま埋もれるのが
    最悪なので、その場合はNoneを返して即時公開に倒す。
    """
    if not spec:
        return None
    from datetime import datetime, timedelta, timezone

    jst = timezone(timedelta(hours=9))
    now = datetime.now(jst)
    try:
        if 'T' in spec:
            when = datetime.fromisoformat(spec.replace('Z', '+00:00'))
            if when.tzinfo is None:
                raise ValueError('公開日時にはタイムゾーンが必要です')
            when = when.astimezone(jst)
        else:
            hh, mm = (int(x) for x in spec.split(":"))
            when = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    except ValueError:
        print(f"[warn] 公開時刻を読めません: {spec!r} (HH:MM で指定してください)",
              file=sys.stderr)
        return None

    # 実行が押した場合。ここで翌日に回すと、その日の成績が翌日に出てしまう。
    #
    # 余裕を5分取っていたが、それが理由で18:57に上げた回が
    # 「19:00は5分以内だから」と即時公開になり、3分早く出た。
    # 動画のアップロードはこの判定より前に終わっていて、
    # ここから先はメタデータを送るだけなので、数十秒あれば足りる。
    if when <= now + timedelta(minutes=1):
        print(f"[info] 指定の {spec} は過ぎている(現在 {now:%H:%M})ため、"
              f"予約せずそのまま公開します")
        return None
    print(f"[info] 公開を予約します: {when:%m/%d %H:%M} JST")
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def link_short_to_longform(yt, date_key: str, long_id: str,
                           path: str = VIDEOS_PATH) -> str:
    """その日のコメント欄ショートの説明欄に、長編への導線を足す。

    なぜ要るのか:
      ショートはフィードが勝手に配ってくれるが、**長編には
      フィードが無い。** 検索と関連から引かれるしかなく、
      登録者14人の段階では関連にも出ない。

      いま人が来ているのはショートのほうなので、そこから繋ぐ。
      同じ日の成績とポストシーズンを扱う長編へ案内する。

      短編を先に上げて、長編を後に上げる順なので、
      短編を作る時点では長編のURLがまだ無い。だから後から足す。

    videos.update は50ユニット。1日1万の枠には十分収まる。
    失敗しても長編の公開には関係ないので、例外は握って進む。
    """
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "記録が読めません"
    rec = (data.get("morning_voices") or {}).get(date_key)
    if not rec or not rec.get("video_id"):
        return f"{date_key} のコメント欄ショートが記録にありません"
    vid = rec["video_id"]
    try:
        got = yt.videos().list(part="snippet", id=vid).execute()
        items = got.get("items") or []
        if not items:
            return f"{vid} が見つかりません"
        sn = items[0]["snippet"]
        desc = sn.get("description") or ""
        linked = replace_longform_link(desc, long_id)
        if linked == desc:
            return "既に入っています"
        sn["description"] = linked
        yt.videos().update(part="snippet", body={
            "id": vid, "snippet": sn}).execute()
        return f"{vid} の説明欄に足しました"
    except Exception as e:                       # noqa: BLE001
        return f"足せませんでした: {str(e)[:120]}"


def record_video(kind: str, date_key: str, video_id: str,
                 title: str, path: str = VIDEOS_PATH,
                 publish_at: str | None = None, preview_binding: dict | None = None,
                 host_tracking: dict | None = None, privacy: str | None = None,
                 experiment: dict | None = None, source_topics: list | None = None,
                 soccer_scorer_snapshot: list | None = None) -> None:
    """
    その日の動画のIDを残す。

    アーカイブページや選手ページから「この日の動画」へ辿れるようにするため。
    サイトと動画が別々に存在していて相互に行き来できない状態だったので、
    まずIDを記録するところから繋ぐ。
    """
    from datetime import datetime, timezone

    p = pathlib.Path(path)
    data = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
    entry = {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "title": title,
        "published_at": datetime.now(timezone.utc).isoformat(),
    }
    # 予約投稿は公開時刻まで非公開のまま。サイトがそれを知らずに並べると、
    # その間リンクを踏んだ人が見られない動画に当たる。
    if publish_at:
        entry["publish_at"] = publish_at
    if preview_binding is not None:
        entry['preview_binding']=preview_binding
    if source_topics is not None:
        entry['source_topics'] = source_topics
    if soccer_scorer_snapshot is not None:
        entry['soccer_scorer_snapshot'] = soccer_scorer_snapshot
    if experiment:
        entry.update(experiment)
    if host_tracking:
        entry.update(host_tracking)
    if privacy is not None or host_tracking:
        entry['privacy'] = privacy or 'public'
    data.setdefault(kind, {})[date_key] = entry
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    from publication_writer import mirror_documents, root_for
    mirror_documents({'published_videos': {kind: {date_key: entry}}}, root=root_for(p))
    print(f"[info] 動画を記録しました: {kind}/{date_key} -> {path}")


def load_hook(narration_path: str) -> dict:
    """
    動画の1枚目に使ったフックを、ナレーション原稿から読む。

    タイトルと動画の冒頭を同じ文言にするため。別々に組み立てると
    「サムネでは連続安打の話なのにタイトルは日付だけ」といった食い違いが出る。
    """
    try:
        data = json.loads(pathlib.Path(narration_path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    for s in data.get("segments", []):
        if s.get("kind") == "intro":
            return (s.get("meta") or {}).get("hook") or {}
    return {}


def weekly_lead(archive_dir: str = "archive") -> str:
    """
    週次タイトルの先頭に置く、その週いちばん目立った出来事。

    「今週の注目試合まとめ」だけでは、中身が何も想像できず開く理由にならない。
    連勝がどこまで伸びたか・どこで止まったかは、その週を一言で表す事実になる。
    """
    try:
        import pathlib as _p
        import sys as _s

        _s.path.insert(0, str(_p.Path(__file__).resolve().parent))
        import weekly_stats as ws

        week = ws.load_week(_p.Path(archive_dir))
        streaks = (ws.compute_verdict(week) or {}).get("streaks") or []
    except Exception:
        return ""

    # 数字が大きいものから拾う。7連勝は3連勝より目を引く
    parts = []
    for s in sorted(streaks, key=lambda x: -x["n"])[:2]:
        if s["kind"] == "連勝":
            parts.append(f"{s['team']}{s['n'] + 1}連勝"
                         if s["won"] else f"{s['team']}連勝ストップ")
        else:
            parts.append(f"{s['team']}連敗脱出"
                         if s["won"] else f"{s['team']}{s['n'] + 1}連敗")
    return "、".join(parts)


# 競技ごとの見出しとタグ。同じ日次の仕組みを別competitionに載せるとき、
# 変わるのはここだけになるようにまとめておく。
# MLBの文言は既存のまま(過去の動画と並びを揃えるため)。
SPORTS = {
    "mlb": {
        "badge": "【MLB】",
        "source": "データ: MLB Stats API",
        "tags": ["MLB", "メジャーリーグ", "野球", "注目試合", "コレスポ"],
    },
    "soccer": {
        "badge": "【欧州サッカー】",
        "source": "データ: football-data.org",
        "tags": ["サッカー", "海外サッカー", "欧州サッカー",
                 "注目試合", "コレスポ"],
    },
}


def weekly_description_lines(archive_dir: str) -> list:
    """
    週次の説明文に載せる、その週の実数。

    どれもアーカイブに記録されている値を数えただけなので、言い切ってよい。
    「熱戦が続きました」のような感想は書かない。数えたことだけを書く。
    """
    try:
        import weekly_stats as ws

        week = ws.load_week(pathlib.Path(archive_dir))
        if not week:
            return []
        v = ws.compute_verdict(week)
    except Exception as e:  # noqa: BLE001
        print(f"[warn] 週の集計を作れませんでした: {e}", file=sys.stderr)
        return []

    lines = ["■ この週の数字"]
    for value, label in ws.verdict_lines(v):
        lines.append(f"・{label}: {value}")
    lines.append("")

    streaks = v.get("streaks") or []
    if streaks:
        lines.append("■ 連勝・連敗はどうなったか")
        for s in streaks[:6]:
            lines.append(f"・{s['team']} {s['n']}{s['kind']}中 "
                         f"→ {s['result']}（{s['matchup']} {s['score']}）")
        lines.append("")
    return lines


def thread_replies(path: str = "data/local_voices.json") -> int:
    """やり取りとして紹介した一言に、返信が何件付いていたか。無ければ0。"""
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    for v in d.get("voices") or []:
        if v.get("is_thread") and v.get("reply_ja"):
            try:
                return int(v.get("replies") or 0)
            except (TypeError, ValueError):
                return 0
    return 0


def voiced_japanese(path: str = "data/local_voices.json") -> list:
    """その日のコメントで、名前が挙がった日本人選手。

    なぜ題に出すのか:
      コメント欄の回は8/11〜9/8で18本・平均132再生・登録0。同じ時間帯に
      出している「現地の報道」は平均305・登録+1で、違いは題に日本人選手の
      名前が入るかどうかだった。全体でも、題に名前がある53本は平均395再生・
      登録+12、無い88本は平均192・登録0。

      ここは「カブス vs ブリュワーズ 現地のファンは何と言ったか」で、
      日本人選手が試合に出ていても題からは分からない。

    嘘にしないために:
      **所属しているだけでは出さない。**コメントの文面に名前が
      挙がった選手だけを返す(local_voices の jp_players)。
      「◯◯への声」と書いて中身が別人の話だったら、題が嘘になる。
    """
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for v in (d.get("voices") or []):
        for n in (v.get("jp_players") or []):
            if n and n not in out:
                out.append(n)
    return out


def load_profile(path: str) -> dict:
    """「今日の1人」の材料。無ければ空。"""
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def top_headline(path: str = "data/local_reporters.json",
                 limit: int = 42, max_age_hours: int = 20) -> str:
    """その日の現地の見出し(日本語)。無ければ空。

    古いものは使わない。
      集めてくる見出しには前日のものが混ざる(実際、上位6件のうち2件が
      前日だった)。それをタイトルの先頭に置いて日付を「8月21日」と
      書くと、一昨日の出来事を今日のことのように出すことになる。

    タイトルの先頭に置くので短く切る。切るときは句点を先に探す——
    空白のほうが後ろにあっても、そちらで切ると「達成、NL」のように
    文の途中で終わる。
    """
    try:
        heads = json.loads(pathlib.Path(path).read_text(
            encoding="utf-8")).get("headlines") or []
    except (json.JSONDecodeError, OSError):
        return ""
    now = datetime.now(timezone.utc)
    for h in heads:
        jp = (h.get("jp") or "").strip()
        if not jp:
            continue
        at = h.get("at")
        if at:
            try:
                when = parsedate_to_datetime(at)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                if (now - when).total_seconds() > max_age_hours * 3600:
                    continue
            except (TypeError, ValueError):
                pass
        if len(jp) <= limit:
            return jp
        head = _clip(jp, limit)
        if head:
            return head
        # 収まらない見出しは、切らずに次へ回す
    return ""


# 打ち消しの語。これが切り落とした側にあると、頭だけ読んだ人には
# 逆の意味が伝わる。
NEGATIONS = ("ない", "ません", "ではなく", "わけでは", "否定")

# 切ったあとに残す最低の長さ。「いいえ」「速報」だけ残っても意味がない。
# 10字にしていたら「大谷翔平が2本塁打」(9字)まで弾いていた。
MIN_HEAD = 8


def title_name(name: str) -> str:
    """題に出す選手名。ラテン文字ならカタカナにする。

    なぜ要るのか:
      実測で、題の先頭がラテン文字の選手名だった回は視聴継続が
      16.9% / 19.0% / 19.1% と、3本とも同じところに固まっていた。
      同じ枠の日本語のフックは42〜50%。日本からの視聴が97.6%で、
      検索されるのもカタカナの名前なので、読めない綴りで始まると
      そこで止まる。

      日次の回はフックの順序を入れ替えて日本語が先に来るようにしたが、
      「今日の1人」はMLB全体から選ぶ枠なので、そもそも日本人でない日が
      ほとんど。名前を変えるのではなく、表記を変える。

      日本語の名前はそのまま。speech_name は読み上げ用なので
      「大谷翔平」を「オオタニ・ショウヘイ」にしてしまう。
      題は目で読むものなので、漢字のままがよい。
    """
    if not name:
        return ""
    if any("ぁ" <= c <= "ヿ" or "一" <= c <= "鿿" for c in name):
        return name                      # 日本語の名前はそのまま
    try:
        import generate_morning_short as _g
        kana = _g.speech_name(name).replace("、", "").strip()
    except Exception:                    # noqa: BLE001
        return name
    # 変換できなかった(綴りがそのまま返る)ときは元のまま
    if not kana or kana == name:
        return name
    if any(c.isascii() and c.isalpha() for c in kana):
        return name
    return kana


def _clip(jp: str, limit: int) -> str:
    """収まる範囲に、文として完結している部分があれば返す。無ければ空。

    読点では切らない。
      「サミー・ソーサが大谷翔平の落選を明かし、ナ・リーグMVPを選出」を
      読点で切ると「大谷翔平の落選を明かし」になる。元は「ソーサが自分の
      投票で大谷を選ばなかった」話なのに、大谷が何かから落選したように
      読める。打ち消しが落ちる例と同じで、切った側に意味が残っている。

      同じ形で「ドジャースが大谷翔平と契約したり」も出かけた。元は
      「…したのは融資のためではない」で、否定が丸ごと落ちていた。

      句点なら文が終わっているので切ってよい。それ以外は切らずに、
      次の見出しへ回す。見出しは毎日5〜6件あるので、1つ飛ばしても
      困らない。
    """
    cut = jp.rfind("。", 0, limit)
    if cut < MIN_HEAD:
        return ""
    head, tail = jp[:cut], jp[cut:]
    if any(n in tail for n in NEGATIONS):
        return ""
    return head


def mlb_title_terms(text: str) -> list:
    """実際の題・原稿にある名前だけを、既存の名簿で検索用に戻す。"""
    import re
    import press_names

    terms = ["MLB"]
    # 保存材料の訳語は名簿の「ブリュワーズ」と異なる。原綴りを残す。
    if 'ブルワーズ' in text:
        terms.append('ブルワーズ')
    for full, aliases in ht.entities():
        if any(ht.present(alias, text) for alias in aliases):
            if full not in terms:
                terms.append(full)
    for full, surname in press_names.SURNAME.items():
        # 題で既存の短縮表記になった選手もフルネームを保持する。
        if re.search(re.escape(surname) + r"(?=[、。がはのにとを｜「」\s]|$)", text):
            if full not in terms:
                terms.append(full)
    return terms


def top_talked_team(path: str = "data/local_buzz.json") -> str:
    """現地で最も名前が挙がった球団。無ければ空。

    再生回数(見られた量)とは別の軸。コメント欄の回が対戦名を
    使うので、現地編はこちらを先頭に置いて、同じ日の2本が
    同じ言葉で始まらないようにする。
    """
    try:
        teams = json.loads(pathlib.Path(path).read_text(
            encoding="utf-8")).get("teams") or []
    except (json.JSONDecodeError, OSError):
        return ""
    if not teams:
        return ""
    top = max(teams, key=lambda t: t.get("mentions") or 0)
    # 1件しか挙がっていない日は「いちばん」と言うほどの差がない
    if (top.get("mentions") or 0) < 2:
        return ""
    return top.get("name") or ""


def us_and_jp_day(us_date: str) -> str:
    """米国の試合日を「米国9月20日（日本時間9月21日）」の形に。

    MLBの試合は米国東部の11時より前には始まらないので、日本時間では
    必ず翌日になる。
    """
    try:
        d = datetime.strptime(us_date or "", "%Y-%m-%d")
    except ValueError:
        return ""
    jp = d + timedelta(days=1)
    return (f"米国{d.month}月{d.day}日（日本時間{jp.month}月{jp.day}日）")


def jst_stamp(utc_text: str) -> str:
    """UTCの時刻を「9月22日15時」の形に。数字がいつの値かを添えるために。"""
    try:
        t = datetime.fromisoformat((utc_text or "").replace("Z", "+00:00"))
    except ValueError:
        return ""
    if t.tzinfo is None:
        return ""
    t = t.astimezone(timezone(timedelta(hours=9)))
    return f"{t.month}月{t.day}日{t.hour}時"


def buzz_top(path: str, video_id=None) -> dict:
    """
    指定した元動画（指定無しなら候補の先頭）。無ければ空。

    コメント欄の回は、タイトルと説明文で「どの試合の話か」を示す必要がある。
    「現地の声」だけでは何の動画か分からず、検索にも当たらない。
    表記は日本語にする(mlb_buzz.json は英語の対戦名で持っている)。
    """
    try:
        data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    vids = data.get("videos") or []
    if video_id is not None:
        vids = [v for v in vids if v.get('video_id') == video_id]
    if not vids:
        return {}
    v = vids[0]
    res = v.get("result") or {}
    # 日付は3つあって、どれも違う。**更新した日を試合の日として書かない。**
    out = {"views": v.get("views"),
           "game_date": v.get("game_date"),        # 米国の日付
           "video_id": v.get("video_id"),
           "published_at": v.get("published_at"),  # 元動画の公開(UTC)
           "fetched_at": data.get("updated_at")}   # 再生回数を取った時刻(UTC)
    if res.get("away_jp") and res.get("home_jp"):
        out["matchup_jp"] = f"{res['away_jp']} vs {res['home_jp']}"
        if res.get("away_score") is not None:
            out["score_line"] = (f"{res['away_jp']} {res['away_score']} - "
                                 f"{res['home_score']} {res['home_jp']}")
    elif v.get("matchup"):
        out["matchup_jp"] = v["matchup"]
    # 何のハイライトかを日本語のひと言で。
    #
    # 公式は選手個人のハイライトも出す。そちらには対戦カードが
    # 入っていないので、以前は英語の題を先頭40字で切ったものが
    # そのまま動画の題になっていた。
    # 「【MLB】CAL RALEIGH HOMERED IN FOUR STRAIGHT AT- 現地のファンは
    #   何と言ったか」——単語の途中で切れていて、しかも
    # 4打席連続本塁打への反応を集めた回だという前提が伝わらない。
    if v.get("topic_jp"):
        out["topic_jp"] = v["topic_jp"]
    return out


# 同じ内容を、動画のほかに音声とサイトでも出している。
#
# これまで説明文に載っていたのはサイトのURLだけだった。通勤中に
# 音声で聞きたい人にも、その選択肢があること自体が伝わっていない。
# 押し付けずに、どの形で受け取れるかだけ並べる。
#
# SNSのアカウント名はここに書かない。Secretsにしか無く、
# 間違ったURLを何百本の説明文へ焼き付けることになる。
def _other_channels() -> list:
    """他のチャネルへの案内。

    同じ内容をBlueskyとThreadsにも出しているのに、動画からそこへ
    辿る道が無かった。ハンドルは投稿のときに使っている秘密から
    そのまま取る。ここへ書き写すと、変えたときに古いまま残る。
    """
    lines = ["サイト: https://collespo.com/",
             "ポッドキャスト(同じ内容を音声で): "
             "https://collespo.com/podcast/feed.xml",
             "RSS: https://collespo.com/feed.xml"]
    bsky = os.environ.get("BLUESKY_HANDLE", "").strip()
    if bsky:
        lines.append(f"Bluesky: https://bsky.app/profile/{bsky}")
    return lines


OTHER_CHANNEL_LINES = _other_channels()


# 横型（通常動画）の種類。ここに無いものはショート扱いになる。
#
# 「kind != weekly」で判定していたので、長編がショート扱いのまま
# 公開された。説明欄に #Shorts が入り、タグにも Shorts が付いていた。
# 種類が増えるたびに同じ間違いが起きるので、集合で持つ。
LANDSCAPE_KINDS = {"weekly", "longform", "soccer_weekly", "soccer_national_long", "soccer_cup_long", "mlb_market_long", "story_long", "soccer_player_long"}


def _postseason_data(path: str = "data/postseason.json") -> dict:
    """進出争い。無ければ空。題と説明文の両方から読む。"""
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def morning_who(players: list, n: int = 3) -> tuple:
    """朝の成績ショートの主役の並べ方。**題と説明文で同じものを使う。**

    9/22は岡本和真1人だけだったのに、題が「岡本和真 ほか｜…ランキング」、
    説明が「岡本和真ほか。」になった。題と説明の2か所で、どちらも人数を
    見ずに「ほか」を付けていた。

    返り値: (先頭に出す名前, 残りがいるか, 名前のある人数)
    """
    # **動画と同じ順（その日の貢献度の高い順）で。**材料のファイルの順
    # （投手が先）のまま先頭3人を取っていて、本塁打の選手が題から
    # 落ちた日が9月に10日あった（Cloud-02 の調べ）。
    try:
        import generate_morning_short as _g
        players = _g.sort_players([p for p in (players or []) if p.get("name")])
    except Exception:                                    # noqa: BLE001
        players = list(players or [])
    names = [p.get("name") for p in players if p.get("name")]
    shown = names[:n]
    return shown, len(names) > len(shown), len(names)


def weekly_jp_names(path: str = "data/weekly_ops.json", n: int = 3) -> str:
    """今週いちばん打った日本人選手の名前を、題の先頭に置く形で返す。

    weekly_ops.py が既に取っているものをそのまま使う。
    取れていない週は空を返し、これまでの題に落ちる。
    """
    try:
        rows = json.loads(pathlib.Path(path).read_text(
            encoding="utf-8")).get("players") or []
    except (OSError, json.JSONDecodeError):
        return ""
    names = [title_name(r.get("name") or "") for r in rows[:n]
             if r.get("name")]
    if not names:
        return ""
    return "・".join(names) + ("ほか" if len(rows) > len(names) else "")


def _race_data(path: str = "data/soccer_race.json") -> dict:
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _soccer_race_title() -> str:
    """順位争いの題。材料が無ければ空（呼ぶ側が既定に落とす）。"""
    try:
        import soccer_race
        return soccer_race.title_of(_race_data())
    except Exception:                            # noqa: BLE001
        return ""


def _json_or_empty(path: str) -> dict:
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _soccer_race_lines() -> list:
    """説明文に並べる、線の前後。**画面に出したものと同じ数字。**"""
    race = _race_data()
    out = []
    by_code = {c["code"]: c for c in (race.get("competitions") or [])}
    for code in (race.get("picked") or []):
        comp = by_code.get(code) or {}
        out.append("【%s】" % comp.get("name_jp", code))
        for ln in (comp.get("lines") or [])[:2]:
            ins = (ln.get("inside") or [])[-1:]
            outs = (ln.get("outside") or [])[:1]
            if not (ins and outs):
                continue
            out.append("%s　%d位 %s 勝点%s ／ %d位 %s 勝点%s"
                       % (ln.get("label", ""),
                          ins[0]["position"], ins[0]["team"],
                          ins[0]["points"],
                          outs[0]["position"], outs[0]["team"],
                          outs[0]["points"]))
        for x in (comp.get("jp") or [])[:4]:
            near = (x.get("lines") or [{}])[0]
            out.append("%d位 %s %s%s"
                       % (x["position"], x["club_jp"], x["name"],
                          "（%s）" % near["text"] if near.get("text") else ""))
        out.append("")
    return out


def _soccer_leaders_lines() -> list:
    """得点王・アシスト王争いの説明文。画面と同じ数字だけを並べる。"""
    data = _json_or_empty("data/soccer_leaders.json")
    story = data.get("story") or {}
    snap = story.get("snap") or {}
    if not snap:
        return []
    try:
        import soccer_leaders as _sl
        unit = _sl.UNIT.get(story.get("section"), "点")
        label = _sl.SECTION_JP.get(story.get("section"), "得点王")
    except Exception:                            # noqa: BLE001
        unit, label = "点", "得点王"
    out = ["%sの%s争いです。" % (story.get("league_jp", ""), label), ""]
    for row in (snap.get("top") or [])[:10]:
        # 日本語の名前が表にある選手だけ（英字のまま出さない）
        if not row.get("name_jp"):
            continue
        out.append("%d位 %s（%s） %s%s %s試合"
                   % (row.get("rank"), row.get("name_jp"),
                      row.get("team_jp") or "", row.get("value"), unit,
                      row.get("matches") or "-"))
    jp = [r for r in (snap.get("jp") or []) if r.get("name_jp")]
    if jp:
        out += ["", "日本人選手"]
        for row in jp[:4]:
            out.append("%d位 %s %s%s"
                       % (row.get("rank"), row.get("name_jp"),
                          row.get("value"), unit))
    base = story.get("baseline_date")
    out += [""]
    if base:
        try:
            d = __import__("datetime").date.fromisoformat(base)
            out.append("比べの基準は%d月%d日の前回の記録です。" % (d.month, d.day))
        except ValueError:
            pass
    out += ["数字はESPNの今季成績です。同点は同順位で並べています。", ""]
    return out


def club_display_title(title: str) -> str:
    """題のクラブの古い書き方（「マンチェスター・シティ」など）を表示名に（Opus-33、10/14）。

    表は notability_engine の1か所（data/club_display_names.json、帯・説明欄と同じ。Opus-32 の
    club_display_text）。その関数がまだ無い版では、題をそのまま返す（ここで別の表は持たない）。
    """
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    import notability_engine as ne
    fix = getattr(ne, "club_display_text", None)
    return fix(title) if fix else title


def build_metadata(games_path: str, date_label: str, kind: str = "daily",
                   narration_path: str = "public/narration.json",
                   archive_dir: str = "archive",
                   morning_players: list = None,
                   morning_mode: str = "players",
                   sport: str = "mlb",
                   buzz_path: str = "data/mlb_buzz.json",
                   profile_path: str = "data/player_profile.json",
                   topic: str = "",
                   jp_names: list | None = None,
                   jp_team: list | None = None,
                   jp_team_name: str = "",
                   longform_mode: str = "voices",
                   longform_subject: str = "") -> dict:
    """タイトル・説明文・タグを、その日のデータから組み立てる"""
    if kind in ['soccer_cup_long', 'mlb_market_long']:
        return __import__('scheduled_longs').metadata(_json_or_empty(narration_path),
            pathlib.Path(narration_path).with_name('render_timeline.json'))
    if kind == 'long_highlight':
        return __import__('scheduled_longs').highlight_metadata(_json_or_empty(narration_path))
    if kind in ('story_long', 'soccer_player_long'):
        return __import__(kind).metadata(_json_or_empty(narration_path),
                                                       pathlib.Path(narration_path).parent/'render_timeline.json')
    if kind == 'soccer_weekly':
        return __import__('soccer_weekly_long').metadata(_json_or_empty(narration_path),
                                                       pathlib.Path(narration_path).parent/'render_timeline.json')
    if kind == 'soccer_national_long':
        return __import__('soccer_national_long').metadata(_json_or_empty(narration_path),
                                                         pathlib.Path(narration_path).parent/'render_timeline.json')
    if kind == 'soccer_club_topic':
        return __import__('soccer_club_topics').metadata(_json_or_empty(narration_path))
    if kind in ('soccer_national_topic', 'soccer_analysis_topic', 'mlb_market_topic'):
        return __import__('soccer_national_topics').metadata(_json_or_empty(narration_path))
    if kind == 'soccer_stake':
        return __import__('soccer_stake').metadata(_json_or_empty(narration_path))
    if kind == 'soccer_national':
        return __import__('soccer_national').metadata(_json_or_empty(narration_path))
    if kind == 'player_story':
        import player_story
        narr = _json_or_empty(narration_path)
        player_story.validate(narr)
        return {'snippet': {'title': __import__('video_titles').public_title(narr['title']), 'description': __import__('host_split').credit(__import__('video_titles').description_head(narr['description'])),
                            'tags': ['MLB', narr['player']['name_jp'], 'コレスポ'],
                            'categoryId': CATEGORY_SPORTS, 'defaultLanguage': 'ja',
                            'defaultAudioLanguage': 'ja'}}
    if kind == 'daily' and sport == 'soccer' and _json_or_empty(narration_path).get('program') == 'soccer_preview_story':
        return __import__('soccer_preview_story').metadata(_json_or_empty(narration_path))
    if kind == 'soccer_results' and _json_or_empty(narration_path).get('program') == 'soccer_results_story':
        return __import__('soccer_results_story').metadata(_json_or_empty(narration_path))
    if kind == 'soccer_race' and _json_or_empty(narration_path).get('program') == 'soccer_race_story':
        return __import__('soccer_race_story').metadata(_json_or_empty(narration_path))
    try:
        data = json.loads(pathlib.Path(games_path).read_text(encoding="utf-8"))
        games = [g for g in data.get("games", []) if g.get("is_notable")][:3]
    except (json.JSONDecodeError, OSError):
        games = []

    # 日次のフック。タイトルと説明文の冒頭で同じものを使う。
    # 注目試合が取れなかった日は空のままになる。
    daily_lead = ""

    if kind == "morning" and morning_mode == "player":
        # 選手名が最も強いフックだと実測で分かっている(32ポイント差)。
        # しかもこの回は「明日の試合」と違って古くならないので、
        # あとから名前で検索した人にも同じだけ役に立つ。
        prof = load_profile(profile_path)
        who = title_name(prof.get("name") or "")
        # 到達点があれば、それをタイトルに出す。
        #
        # 実測では「パドレス 6連勝中」が50.2%、「Kevin Gausman 移籍後2登板目」が
        # 19.1%。差は名前の知名度ではなく、数字がその選手の状態を語っているか
        # どうかだった。「30本塁打30盗塁」は誰でも意味が分かる。
        # 「通算成績・今季・受賞歴まとめ」は何も言っていない。
        import player_screens as _ps
        big = _ps.milestone(prof) or prof.get("headline") or ""
        # 今季の数字には「いつ時点か」を添える。
        #
        # 「30本塁打30盗塁」は8月の数字で、9月には31本になる。この回は
        # 日付に縛られない作りにしてあるぶん、10月に見た人には
        # どの時点の話か分からない。枠の名前(今日の1人)は入れない
        # ——入れた瞬間に翌日から古い動画になる——が、
        # 数字の時点だけは書いておく。それで古びても嘘にはならない。
        asof = f"（{date_label}時点）" if big and "今シーズン" in big else ""
        title = (f"【MLB】{who}"
                 + (f"｜{big}{asof}" if big else "")
                 + "｜通算成績・受賞歴まとめ #Shorts")
    elif kind == "morning" and morning_mode == "postseason":
        # 進出争いの回。**題も「昨日と何が違うか」を先に出す。**
        # 順位表は毎日出しても、変わらない日は開く理由が無い。
        # 変わった日はそれが検索される言葉になる（球団名＋進出）。
        ps = _postseason_data()
        ch = (ps.get("changes") or [])
        if ch:
            lead = ch[0]["text"].replace(" が", "が")
            title = (f"【MLB】{lead}｜{date_label} "
                     f"{_rw.ps_label(ps)} #Shorts")
        else:
            head = ps.get("headline") or "進出争い"
            title = (f"【MLB】{head}｜{date_label} "
                     f"{_rw.ps_label(ps)} #Shorts")
    elif kind == "morning" and morning_mode == "voices":
        # コメント欄の回。何の試合かがタイトルで分かるようにする。
        # 「現地の声」だけでは、どの試合の話なのか見当が付かない。
        # 検索されるのは球団名なので、対戦を先頭へ置く。
        m = (buzz_top(buzz_path, _json_or_empty(narration_path).get('topic_video_id')) or {})
        # 対戦カードがあればそれ、無ければ何のハイライトかを日本語で。
        card = m.get("matchup_jp") or m.get("topic_jp") or ""
        # **訳せなかった日は英語の動画名がそのまま来る。**9/29の題が
        # 「大谷翔平｜2026 MLB Season Leaders in HR (Schwarber/PCA), Ks
        # (Miz), AVG (Yordan), AND MORE! 現地のファンは…」になった。
        # 日本語が無ければ使わない。長すぎる時も使わない。
        import re as _re
        if card and (not _re.search(r"[ぁ-んァ-ヶ一-龠]", card)
                     or len(card) > 30):
            card = ""
        # 返信が付いた一言を扱った回は、その件数を出す。
        # 「ファンの反応」は毎日同じ言い方になるが、件数はその日だけの数字で、
        # しかも「何を言ったらそんなに返ってきたのか」が残る。
        n = thread_replies()
        # 日付は「更新した日」。付けないと試合の日に読める
        # （9/22の回の試合は米国9/20、日本9/21だった）。
        tail = (f"｜返信{n}件ついたコメント {date_label}更新 #Shorts" if n else
                f"｜{date_label}更新 MLB公式ハイライトのコメント欄 #Shorts")
        # コメントで名前が挙がった日本人選手がいれば、先頭へ。
        # 所属しているだけの日は出さない(voiced_japanese の説明を参照)。
        who = "・".join(voiced_japanese()[:2])
        if who and card and who in card:
            title = f"【MLB】{card} 現地のファンは何と言ったか{tail}"
        elif who and card:
            title = f"【MLB】{who}｜{card} 現地のファンは何と言ったか{tail}"
        elif who:
            title = f"【MLB】{who} 現地のファンは何と言ったか{tail}"
        elif card:
            title = f"【MLB】{card} 現地のファンは何と言ったか{tail}"
        else:
            # 試合名が取れない日の予備。「現地で最も見られた」は集めた範囲の1位を言い過ぎる
            # （説明文の決まりと同じ。10/13 にこの予備の題で出て、説明文の検査が落ちた）。
            title = f"【MLB】MLB公式ハイライト 現地のファンは何と言ったか{tail}"
    elif kind == "morning" and morning_mode == "press":
        # 言葉の回。数字の回(local)と主題を分けてあるので、
        # タイトルでも「誰が何と言ったか」を前に出す。
        #
        # 以前は枠の名前だけを先頭に置いていて、7日続けて
        # 「現地メディアは何と言っているか」で始まっていた。
        # 変わるのは日付だけなので、並んだところを見ると
        # 同じ動画を出し直しているようにしか見えない。
        # その日の見出しそのものを先頭へ出す。中身にも実際に出る。
        # 見出しは鉤括弧に入れて、誰の言葉かを先に置く。
        #
        # 「大谷翔平が2本塁打を放つ｜8月21日 …」とだけ書くと、
        # コレスポが試合を報じているように読める。事実は合っていても、
        # 開いた人が期待するのはハイライトで、中身は報道のまとめになる。
        # 引用であることが、題を読んだ時点で分かる形にする。
        chosen = _json_or_empty(narration_path)
        head = chosen['topic_headline'] if 'topic_headline' in chosen else top_headline()
        title = (f"【MLB】現地はこう報じた「{head}」"
                 f"｜{date_label} 番記者の投稿と現地の見出し #Shorts"
                 if head else
                 f"【MLB】現地メディアは何と言っているか"
                 f"｜{date_label} 番記者の投稿と現地の見出し #Shorts")
    elif kind == "morning" and morning_mode == "local":
        # 現地編は主題が違うので、選手名ではなく「現地」を前に出す。
        # 「最も見られた試合は？」だと1試合の話に見えるが、実際は
        # 再生回数の順位と、話題に挙がったチームまで扱っている。
        #
        # ここも先頭が動かない枠だった。対戦名を出すとコメント欄の回と
        # かぶるので、この回だけが持っている軸——現地で最も名前が
        # 挙がったチーム——を先頭に置く。
        team = top_talked_team()
        title = (f"【MLB】現地でいちばん名前が挙がったのは{team}"
                 f"｜{date_label} 再生回数ランキングと話題のチーム #Shorts"
                 if team else
                 f"【MLB】現地で最も注目された試合ランキング"
                 f"｜{date_label} 再生回数と話題のチーム #Shorts")
    elif kind == "morning":
        # 検索されるのは選手名なので、貢献度の高い順に先頭へ置く。
        # 2人以上の日は、順位をつけていることを題にも出す。
        # **1人の日は並べていないので「ほか」も「ランキング」も言わない。**
        shown, more, count = morning_who(morning_players)
        if count == 1:
            p = next(x for x in morning_players if x.get("name"))
            team = f"{p['team_jp']} " if p.get("team_jp") else ""
            line = f"、{p['headline']}" if p.get("headline") else ""
            title = (f"【MLB】{team}{shown[0]}{line}｜{date_label}の"
                     f"日本人選手 #Shorts")
        elif shown:
            who = "・".join(shown) + (" ほか" if more else "")
            title = (f"【MLB】{who}｜{date_label} 日本人選手 "
                     f"勝利貢献スコア ランキング #Shorts")
        else:
            title = (f"【MLB】{date_label} 日本人選手 "
                     f"勝利貢献スコア ランキング #Shorts")
    elif kind == "verdict":
        # 縦型ショート。予測の的中ではなく「その後どうなったか」を扱うので、
        # 「当たった/外れた」という言い方はタイトルでも使わない
        title = (f"【MLB】注目した試合、どうなった？"
                 f"｜{date_label} 先週の答え合わせ #Shorts")
    elif kind == "longform":
        # 対話の通常動画。
        #
        # ショートと違ってフィードから流れてこない。題とサムネイルを
        # 見て開くかどうかが決まるので、何の話かを先に出す。
        # 「1週間を振り返る」のような枠の名前では、開く理由にならない。
        # **「海外の反応」を題に入れる。**
        #
        # 長編にはフィードが無い。ショートは勝手に配られるが、
        # 通常動画は検索・関連から引かれるしかない。
        # つまり題は「何をする動画か」より前に
        # **「人が打ち込む言葉が入っているか」**で決まる。
        #
        # 「公式コメント欄を読み解く」は正確だが、誰も検索しない。
        # 「海外の反応」は日本語YouTubeで定着している言い方で、
        # まさにこの動画の中身そのもの。
        # 「読み解く」は残す。中身の説明としては、こちらが正しい。
        # **日本人選手の名前が先。**
        #
        # 28日間146本の実測:
        #   題に日本人選手の名前あり  38本  再生/本 468  登録 12人
        #   なし                    108本  再生/本 168  登録  0人
        #
        # 2.8倍で、しかも**登録者は全員こちらから来ている**。
        # 「現地/海外/コメント/反応」は 276 vs 236 で1.17倍。
        # どちらも効くが、桁が違う。名前が取れた日は名前を先に置く。
        jp = [title_name(n) for n in (jp_names or [])][:2]
        if longform_mode == "numbers":
            # その日の数字の回。**コメント欄を読んでいないので
            # 「海外の反応」とは書かない。**中身と題が食い違う。
            #
            # 名前を先に置くのは同じ（実測で再生2.8倍・登録は全部こちら）。
            # 数字の回は出場した選手を必ず拾えるので、名前が毎回入る。
            # 題に名前が無いことが長編のいちばんの弱さだった。
            # 確定後は「進出争い」ではない（race_words.ps_label と同じ判断）
            race = ("ポストシーズン" if _rw.is_settled(_postseason_data())
                    else "進出争い")
            if jp:
                title = (f"【MLB】{'・'.join(jp)}の今日｜"
                         f"成績と{race} {date_label}")
            else:
                # 日付が空の日に「…｜」で終わる題になっていた（10/2〜10/29 の9本）。
                title = f"【MLB】{longform_subject or race + 'の最新情勢'}" + (f"｜{date_label}" if date_label else "")
        elif jp:
            who = "・".join(jp)
            title = (f"【海外の反応】{who}への現地の声｜"
                     f"{topic or 'MLB'} {date_label}")
        elif jp_team:
            # コメントに名前は出ていないが、その球団に日本人選手がいる日。
            #
            # 「◯◯への現地の声」とは書けない（誰も彼の話をしていない）。
            # 書けるのは「◯◯のいる球団の試合のコメント欄」まで。
            # **そこまでなら事実で、名前も題に入る。**
            # 題を強くするために、書いていないことを書かない。
            #
            # 長編は10本で合計24再生。名前が入っていた1本だけが11再生で、
            # 残りは1〜3再生だった。題に名前が無いことが効いている。
            who = "・".join(title_name(n) for n in jp_team[:2])
            team = (jp_team_name or "").strip()
            head = f"{who}のいる{team}" if team else f"{who}の球団"
            title = (f"【海外の反応】{head}｜"
                     f"MLB公式コメント欄を読み解く {date_label}")
        elif topic:
            title = (f"【海外の反応】{topic}｜"
                     f"MLB公式コメント欄を読み解く {date_label}")
        else:
            title = f"【海外の反応】MLB公式コメント欄を読み解く｜{date_label}"
    elif kind == "soccer_voices":
        import soccer_voices
        _voices_material = _json_or_empty(games_path)
        soccer_voices.validate_data(_voices_material, publish=True)
        title = _voices_material['title']
    elif kind == "soccer_results":
        import soccer_results
        title = soccer_results.title(_json_or_empty(games_path))
        if not title:
            raise ValueError("出場した日本人選手がいない日はサッカー結果を投稿しません")
    elif kind == "soccer_week":
        # 欧州の日本人選手の週末。見出し（得点した選手・勝ったクラブ）を先に。
        wk = _json_or_empty("data/soccer_jp_week.json")
        head = wk.get("headline") or "欧州の日本人選手"
        title = f"【欧州サッカー】{head}｜日本人選手の週末 #Shorts"
    elif kind == "soccer_race":
        # 欧州サッカーの順位争い。
        #
        # **題は材料の側で作る**（soccer_race.title_of）。1枚目に立てる
        # 選手と同じ人を選ぶためで、別々に選ぶと題の名前と画面の名前が
        # 違う日ができる。成績の回で一度やっている。
        title = _soccer_race_title()
        title = (f"{title}【欧州サッカー】#Shorts" if title
                 else f"欧州サッカー 順位争い｜{date_label}#Shorts")
    elif kind == "soccer_leaders":
        title = _json_or_empty("data/soccer_leaders.json").get("title") or ""
        title = (f"{title}【欧州サッカー】#Shorts" if title
                 else f"欧州サッカー 得点王争い｜{date_label}#Shorts")
    elif kind == "weekly":
        # 週次まとめは横型の通常動画なので #Shorts は付けない。
        #
        # **題を日本人選手から始める。**
        # 28日の実測で、週次は3本で合計3再生・視聴率3%だった。
        # 「アスレチックス連敗脱出、ヤンキース連勝ストップ｜1週間を振り返る」
        # では、日本の視聴者が開く理由が1つも無い。
        # 同じ期間に、題に日本人選手の名前がある動画は平均392再生・登録12人、
        # 無い動画は164再生・登録1人だった。中身（日本人打者の週間OPS）は
        # もともと入っていたので、**題と並びを中身に合わせる。**
        who = weekly_jp_names()
        if who:
            title = (f"【MLB】{who}｜{date_label} 今週の日本人選手")
        else:
            lead = weekly_lead(archive_dir)
            title = (f"【MLB】{lead}｜{date_label} 1週間を振り返る" if lead
                     else f"【MLB】今週の注目試合と答え合わせ｜"
                          f"{date_label} 週間まとめ")
    elif games:
        # 日付を先頭に置いていたが、「08/07」で検索する人はいない。
        # その日いちばん具体的な事実(動画の1枚目と同じもの)を先頭に出す。
        hook = load_hook(narration_path)
        big = (hook.get("big") or "").strip()
        # 題もカタカナ。ラテン文字で始まる回は視聴継続が半分になる。
        sub = (hook.get("sub_jp") or hook.get("sub") or "").strip()
        lead = f"{sub} {big}".strip() if big else ""
        daily_lead = lead
        top = games[0]
        badge = SPORTS.get(sport, SPORTS["mlb"])["badge"]
        matchup = f"{top.get('home_team_name')} vs {top.get('away_team_name')}"
        # 「明日の注目試合」を先頭に置く。
        #
        # 以前は「パドレス 6連勝中｜ドジャース vs ブリュワーズ ほか
        # 08/16の注目試合【MLB】」の形で、一覧では前半しか見えず、
        # この動画で明日どの試合を見ればいいのかが分かる、という肝心の
        # ことが伝わっていなかった。日付は説明文にもサムネイルにもある。
        # 見出しは1試合ではなく、その回のまとまりで決める。
        # 上位1試合だけで決めると、深夜の試合が1位だった日に
        # 「今夜」へ振れて、毎日の呼び方が安定しない。
        # 競技は先頭に置く。
        #
        # 視聴の95.3%がショートフィードから来る。フィードでは
        # タイトルの先頭しか見えず、「今夜の注目試合【MLB】｜…」だと
        # 競技名が見える前に切れていた。野球だけ、サッカーだけ見たい人が
        # 0.5秒で判断できない。競技名自体が検索語でもあるので、
        # 先頭に置いても捨てた分は小さい。
        # 札は1つだけにする。【MLB】【毎日更新】と重ねると逆効果。
        # 競技名のすぐ後ろに、その日の事実を置く。
        #
        # 「【MLB】明日の注目試合｜…」の形にしていたが、13本並べると
        # 全部が同じ18文字で始まる。ショートのフィードでは題の先頭しか
        # 見えないので、同じ動画を出し直しているようにしか見えない。
        #
        # 競技名を先頭に置く判断はそのまま(野球だけ・サッカーだけ見たい人が
        # 0.5秒で判断できる、競技名自体が検索語でもある)。動かすのは
        # 枠の名前のほう。「明日の注目試合」は毎日同じで、
        # 判別には一切効いていない。
        when = post_common.overall_label(games) or "次"
        slot = f"{when}の注目試合"
        if lead:
            title = f"{badge}{lead}｜{slot}｜{matchup} ほか #Shorts"
        else:
            title = f"{badge}{slot}｜{matchup} ほか #Shorts"
        if kind == 'daily' and sport == 'mlb':
            from daily_focus import cover_metadata
            try:
                cover = cover_metadata(games, hook)
                title = cover['title']
                daily_lead = f"{cover['subject']} {cover['fact']}"
            except ValueError:
                pass  # Older narration may not contain a usable game reference.
    else:
        title = (f"{SPORTS.get(sport, SPORTS['mlb'])['badge']}"
                 f"{date_label}の注目試合 #Shorts")
    _soccer_v4 = _json_or_empty(narration_path) if narration_path else {}
    _soccer_mode = 'preview' if kind == 'daily' and sport == 'soccer' else 'race' if kind == 'soccer_race' else 'week' if kind == 'soccer_week' else None
    if os.environ.get('COLLESPO_SHORT_LOOK') == 'v4' and _soccer_mode and _soccer_v4.get('soccer_v4_mode') == _soccer_mode:
        title = _soccer_v4['title']
    title = title.replace("  ", " ").strip()
    # 選手ごとのシリーズ（作業153・本人 10/9「今日」に）: 題の頭を「【MLB】〇〇の今日｜…」にそろえ、
    # 説明欄の2行目にその選手の回の一覧を置く。リポジトリ変数 SERIES_TITLE=1 のときだけ。
    series_main = []
    if os.environ.get("SERIES_TITLE") == "1":
        try:
            import series as _series
            rk = record_kind(kind, morning_mode, sport)
            series_main = _series.main_players(title, rk, _series.load_roster())
            if series_main:
                title = _series.series_title(title, series_main, rk)
        except Exception as e:                      # noqa: BLE001  題が作れないなら元の題で出す
            print(f"[warn] シリーズの題を作れません（元の題のまま）: {e}")
            series_main = []
    # 選手名と球団名を新聞の書き方に（「村上宗隆のホワイトソックス」→「村上ホワイトソックス」。10/10 本人）
    import video_titles
    title = video_titles.public_title(title, soccer=(sport == 'soccer' or kind in (
        'soccer_race', 'soccer_leaders', 'soccer_week', 'soccer_results', 'soccer_voices')))
    import soccer_title_v2
    _title_v2_data = None
    if soccer_title_v2.enabled() and (kind == 'soccer_results' or kind == 'daily' and sport == 'soccer'):
        _title_v2_data = _json_or_empty(games_path)
        if kind == 'soccer_results':
            title = soccer_title_v2.results_title(_title_v2_data)
        elif _title_v2_data.get('preview_angles_version') != 1:
            _focus = soccer_title_v2.preview_head(_title_v2_data)
            if _focus:
                title = soccer_title_v2.title(_focus['head'], _focus['league'])

    if kind == 'daily' and sport == 'soccer':
        _angle_data = _title_v2_data or _json_or_empty(games_path)
        if _angle_data.get('preview_angles_version') == 1:
            import soccer_preview_angles
            title = soccer_preview_angles.preview_title(_angle_data)

    _content_narration = _json_or_empty(narration_path)
    _single_press = (kind=='morning' and morning_mode=='press' and _content_narration.get('opening_check',{}).get('passed'))
    if _single_press:
        head=next((row['said'].rstrip('。') for seg in _content_narration.get('segments',[]) for row in seg.get('meta',{}).get('quote_rows',[]) if row.get('read') and not row.get('fact')),head)
    mlb_title_v2 = (os.environ.get('COLLESPO_MLB_TITLE_V2') == 'on'
                    and kind == 'morning' and morning_mode in ('press', 'voices'))
    mlb_search_terms = []
    if mlb_title_v2:
        original_title = title
        if morning_mode == 'press':
            # top_headline の句点・否定・次候補への処理をそのまま使う。
            subject = head
            title = f'「{head}」｜現地の報道 #Shorts' if head else 'MLB 現地の報道まとめ #Shorts'
        else:
            short_card = card.removesuffix('のハイライト')
            subject = short_card if (who and who in short_card) else '｜'.join(x for x in (who, short_card) if x)
            # 主題の言葉は材料のまま。説明だけを短い定型にする。
            title = (f'{subject}に現地ファンの声 #Shorts' if subject
                     else 'MLB公式ハイライトに現地ファンの声 #Shorts')
        title = video_titles.public_title(title)
        _raw_tail = None if morning_mode == 'press' else (m.get('matchup_jp') or m.get('topic_jp'))
        raw_subject = (head if morning_mode == 'press' else
                       (_raw_tail if (who and _raw_tail and who in _raw_tail) else
                        '｜'.join(x for x in (who, _raw_tail) if x)))
        narration_text = '\n'.join(str(s.get('text') or '') for s in
                                    _json_or_empty(narration_path).get('segments', []))
        mlb_search_terms = mlb_title_terms(raw_subject)
        if raw_subject and raw_subject not in mlb_search_terms:
            mlb_search_terms.append(raw_subject)
        mlb_search_terms = list(dict.fromkeys(mlb_search_terms + mlb_title_terms(narration_text)))

    # 説明文の冒頭。YouTubeは「もっと見る」より前の数行しか出さないので、
    # そこに定型文を置くと、一覧でも検索結果でも情報がゼロになる。
    # タイトルと同じく、具体的な事実を先に置く。
    if kind == "morning" and morning_mode == "player":
        prof = load_profile(profile_path)
        bio = prof.get("bio") or {}
        lines = [f"{prof.get('name','')}（{prof.get('team','')}）を、"
                 "MLB公式データからまとめました。", ""]
        # 画面と同じ日本語表記にする。APIのキー名をそのまま並べると
        # 「games 1152 avg .282 hr 307」になり、検索にも読み手にも効かない。
        import player_screens as _ps
        for label, key in (("通算", "career"), ("今季", "this_season"),
                           ("昨季", "last_season")):
            s = _ps.stat_line(prof, prof.get(key) or {})
            if s:
                lines.append(f"・{label}: {s}")
        if bio.get("debut"):
            lines.append(f"・MLBデビュー: {bio['debut']}")
        if bio.get("birth_city"):
            lines.append(f"・出身: {bio['birth_city']}")
        aw = prof.get("awards") or []
        if aw:
            lines += ["", "主な受賞歴"]
            lines += [f"・{a['season']} {a['name']}" for a in aw]
        lines += ["",
                  "数字はMLB公式データをそのまま集計したものです。",
                  "現地の言葉は翻訳したもので、コレスポの見解ではありません。"]
    elif kind == "morning" and morning_mode == "postseason":
        ps = _postseason_data()
        ch = ps.get("changes") or []
        lines = (["MLBのポストシーズンを、シリーズごとの勝敗で毎日。", ""]
                 if ps.get("phase") == "postseason" else
                 ["MLBのポストシーズン進出争いを、毎日その日の数字で。", ""])
        if ch:
            lines.append("今日動いたところ:")
            lines += ["・" + c["text"] for c in ch[:5]]
        else:
            lines.append("今日は順位に動きがありませんでした。")
        if _rw.is_settled(ps):
            # **確定したあとは、マジックも「今日終わったら」も無い。**
            lines += ["",
                      "・ワイルドカードシリーズ … 3戦制、2勝で勝ち抜け",
                      "・地区シリーズ … 5戦制、3勝で勝ち抜け",
                      "・リーグ優勝決定シリーズ／ワールドシリーズ … "
                      "7戦制、4勝で勝ち抜け",
                      "・王手 … あと1勝で勝ち抜け",
                      "",
                      "数字はMLB公式データ（statsapi.mlb.com）から"
                      "そのまま引いています。", ""]
        else:
            lines += ["",
                      "・マジックナンバー … あと何勝（または相手の何敗）で"
                      "地区優勝が決まるか",
                      "・ワイルドカード … 地区優勝を逃しても進出できる3枠",
                      "・今日終わったら … いまの順位のままなら、"
                      "どの組み合わせになるか",
                      "",
                      "数字はMLB公式データ（statsapi.mlb.com）から"
                      "そのまま引いています。",
                      "同率の球団がいる日は、直接対決の結果で順番が"
                      "入れ替わることがあります。", ""]
    elif kind == "morning" and morning_mode == "voices":
        top = buzz_top(buzz_path, _json_or_empty(narration_path).get('topic_video_id')) or {}
        # **更新した日・試合の日・元動画は別。**以前は
        # 「{date_label}のメジャーリーグで」と書き、更新日を試合日に見せて
        # いた（9/22の回は米国9/20の試合）。「現地で最も見られた」も、
        # 集めた範囲の中での1位を言い過ぎていた（Codexの内容点検）。
        lines = [f"{date_label}更新。" + (
            "直近7日に扱った題材を除き、採用したMLB公式動画のコメント欄を紹介します。"
            if top.get('video_id') else "今回採用した現地の投稿とコメントを紹介します。"), ""]
        if top.get("matchup_jp"):
            lines.append(f"・試合: {top['matchup_jp']}")
        game_day = us_and_jp_day(top.get("game_date"))
        if game_day:
            lines.append(f"・試合日: {game_day}")
        if top.get("score_line"):
            lines.append(f"・結果: {top['score_line']}")
        if top.get("video_id"):
            lines.append(f"・元動画: https://youtu.be/{top['video_id']}")
        if top.get("views"):
            when = jst_stamp(top.get("fetched_at"))
            lines.append(f"・MLB公式ハイライトの再生回数: {top['views']:,}回"
                         + (f"（{when}時点）" if when else ""))
        n = thread_replies()
        if n:
            lines.append(f"・最も返信の付いたコメント: 返信{n}件"
                         "（その返信も訳して紹介しています）")
        lines += ["",
                  "コメントは翻訳したもので、コレスポの見解ではありません。",
                  "賛成・批判・中立の別と、高評価の数を画面に出しています。",
                  "現地の報道（番記者と見出し）は別の動画で出しています。"]
    elif kind == "morning" and morning_mode == "press":
        if _single_press:
            lines=[head,'',f'{date_label}、1件の報道の本文・要約を紹介します。',
                   '引用は翻訳で、コレスポの見解ではありません。']
        else:
            lines = [f"{date_label}のメジャーリーグについて、"
                     "現地の報道をまとめました。", "",
                     "・現地の番記者がSNSに書いた投稿（実名・所属媒体つき）",
                     "・現地メディアの見出し（選手名で検索して取得）", "",
                     "いずれも翻訳したもので、コレスポの見解ではありません。",
                     "ファンのコメント欄と、数字で見る「現地での注目度」は"
                     "別の動画で出しています。"]
        from article_sources import references
        lines += references(_json_or_empty(narration_path))
    elif kind == "morning" and morning_mode == "local":
        lines = [f"{date_label}のメジャーリーグについて、"
                 "現地でどれだけ注目されたかをまとめました。", "",
                 "・MLB公式ハイライトの再生回数（見られた量）",
                 "・r/baseball と現地メディアでの言及数（語られた量）",
                 "・現地の投稿を翻訳した「現地の声」", "",
                 "数字はいずれも公開されているものです。"
                 "「現地の声」は翻訳であり、当チャンネルの見解ではありません。", ""]
    elif kind == "morning":
        shown, more, count = morning_who(morning_players)
        if count == 1:
            lines = [f"{date_label}のメジャーリーグから、"
                     f"{shown[0]}の成績です。", ""]
        else:
            head = ("、".join(shown) + ("ほか" if more else "") + "。"
                    if shown else "")
            lines = [f"{head}{date_label}のメジャーリーグから、"
                     "日本人選手の成績をまとめました。", ""]
        for p in (morning_players or [])[:8]:
            lines.append(f"・{p.get('name')} … {p.get('headline')}")
        # **公式なのは成績だけ。**点数はコレスポが付けている。
        # 以前は「MLB公式データをそのまま集計」と書き、点数まで公式に
        # 見えていた（9/22 Codexの内容点検で指摘）。
        lines += ["", "成績はMLB公式データです。動画内の「勝利貢献スコア」は"
                  "コレスポ独自の指標で、公式の記録ではありません。", ""]
    elif kind == "verdict":
        lines = [
            "コレスポが先週「◯連勝中だから注目」として取り上げた試合が、"
            "実際どうなったかを確かめます。",
            "",
            "毎日その日の注目試合を理由つきで出し、結果まで記録しているので"
            "言える内容です。勝敗を予想しているわけではありません。",
            "",
        ]
    elif kind == "longform":
        # 長編の説明文が「明日の注目試合」のままだった。
        # 中身と1文字も合っていないものを、公開した動画に付けていた。
        # 通常動画は検索から引かれるので、説明文はそのまま検索の材料。
        if longform_mode == "numbers":
            settled = _rw.is_settled(_postseason_data())
            lines = [
                ("その日の日本人選手の成績、" if jp_names else "")
                + ("ポストシーズンのシリーズの勝敗、" if settled
                   else "進出争いの動き、")
                + "名前のある指標での位置を、"
                "ずんだもんと四国めたんが数字で追います。",
                "",
                "・成績と順位はMLB公式データ（statsapi.mlb.com）"
                "から引いたものだけを使っています",
                "・打球の飛距離と速度はBaseball Savant（Statcast）の計測値です",
                ("・シリーズの勝敗は、どちらの球団から見た数字かまで書いています"
                 if settled else
                 "・進出争いは、圏内か圏外かまで言葉で書いています"),
                "・**予想はしません。**記録として確定していることだけを話します",
                "",
            ]
        else:
            lines = [
                (f"{topic}。" if topic else "")
                + "その日いちばん見られたMLB公式ハイライトの"
                  "コメント欄を、ずんだもんと四国めたんが読み解きます。",
                "",
                "・コメントは現地のものをそのまま翻訳しています。"
                "コレスポの意見ではありません",
                "・賛否が割れているときは、両方そのまま出します",
                "・数字はMLB公式データ（statsapi.mlb.com）から引いたものだけ"
                "を使っています",
                "",
                "ハイライト動画そのものはMLB公式チャンネルのものです。"
                "コレスポは、その動画とコメント欄を毎日見て話す番組です。",
                "",
            ]
    elif kind == "soccer_results":
        import soccer_results
        lines = soccer_results.description_lines(_json_or_empty(games_path))
    elif kind == "soccer_voices":
        import soccer_voices
        lines = soccer_voices.description_lines(_json_or_empty(games_path))
    elif kind == "soccer_week":
        import soccer_jp_week as _sjw
        wk = _json_or_empty("data/soccer_jp_week.json")
        lines = ["欧州5大リーグの日本人選手の、週末の結果です。", ""]
        lines += ["・" + _sjw.line(r) for r in (wk.get("rows") or [])[:12]]
        lines += ["",
                  "クラブの結果は5大リーグすべて（football-data.org）。"
                  "選手本人の出場時間・得点・アシストは、公式データがある"
                  "プレミアリーグのみ載せています。ほかのリーグの選手の"
                  "出場は、この動画では扱っていません。", ""]
    elif kind == "soccer_race":
        import soccer_race
        _words = soccer_race.line_words(_race_data())
        lines = [f"欧州サッカーの順位争いを、{_words or '順位'}の境目で"
                 "区切って見ます。順位と勝ち点はすべて公式の順位表の"
                 "数字です。", ""]
        lines += _soccer_race_lines()
    elif kind == "soccer_leaders":
        lines = _soccer_leaders_lines()
    elif kind == "weekly":
        # 10分の動画に1行しか説明が無かった。週次はこのチャンネルの本命で、
        # 検索も関連動画も説明文を読む。中身はアーカイブに全部あるので使う。
        _who = weekly_jp_names()
        lines = [(f"{_who}。" if _who else "")
                 + "今週の日本人選手の成績と、1週間の注目試合を"
                   "結果とあわせて振り返ります。", ""]
        lines += weekly_description_lines(archive_dir)
    else:
        head = f"{daily_lead}。" if daily_lead else ""
        lines = [f"{head}{date_label} の注目試合を、"
                 "なぜ注目なのかの理由つきで紹介します。", ""]
    # 試合の一覧は日次のためのもの。長編と週次には付けない。
    # 長編の説明文に「明日の注目試合」が並んでいて、中身と合わなかった。
    # 試合の一覧は「明日の注目試合」のためのもの。
    # 長編にも進出争いにも関係が無い（中身と食い違う）。
    _no_games = kind in ("longform", "weekly", "morning", "soccer_results", "soccer_voices")
    for i, g in enumerate([] if _no_games else games, 1):
        lines.append(
            f"{i}. {g.get('start_time_jst')} "
            f"{g.get('home_team_name')} vs {g.get('away_team_name')}"
        )
        for r in (g.get("reasons") or [])[:2]:
            if r.get("visible", True) and r.get("text"):
                lines.append(f"   ・{r['text']}")
        lines.append("")
    if mlb_title_v2:
        # 元の題の情報（日付・返信数・枠の説明）と本文を全部残す。
        # 検索語は tags と「#MLB #選手名」の行で足りる。冒頭は元の題1行だけ。
        lines = [original_title.removesuffix(' #Shorts').strip(), '', *lines]
    editorial_text = title + "\n" + "\n".join(lines)
    # 順位争いは必ずサッカー。**渡し忘れると #MLB が付く。**
    # 区分から分かることを、呼ぶ側の引数に頼らない。
    if kind in ("soccer_race", "soccer_week", "soccer_results", "soccer_voices"):
        sport = "soccer"
    public_hashtags = ht.select(editorial_text, 'youtube', sport=sport,
                                shorts=kind not in LANDSCAPE_KINDS)
    lines += [
        ht.display(public_hashtags),
        "",
        *daily_lineup_lines(),
        "",
        # 同じ枠の前回まで。検索から来た人が次の1本へ行けるように。
        *related_lines("morning_" + morning_mode
                       if kind == "morning" and morning_mode
                       and morning_mode != "players"
                       else ("morning" if kind == "morning" else kind)),
        *OTHER_CHANNEL_LINES,
        "",
        "※試合データは公式のデータをもとに自動生成しています。",
        "※放送予定は変更される場合があります。各配信サービスで最新情報をご確認ください。",
        "",
        "―――",
        ("音声: VOICEVOX:ずんだもん / VOICEVOX:四国めたん"
         if kind == "longform"
         # 得点王争いなど、v4 の枠でもずんだもんが話す回は2人とも載せる（11/25 見本で抜けていた）。
         or any(seg.get("speaker") in (3, "3") for seg in (_soccer_v4.get("segments") or []))
         else "音声: VOICEVOX:四国めたん" if kind in ("soccer_results", "soccer_voices") or (os.environ.get('COLLESPO_SHORT_LOOK') == 'v4' and _soccer_mode and _soccer_v4.get('soccer_v4_mode') == _soccer_mode)
         # 台本が全部めたんなら、見た目の版に関係なくめたんを載せる。
         # 12/19・12/20 の毎日のサッカー（v6・めたん1人）で「ずんだもん」と書き、投稿前の検査で止まった。
         or (bool(_soccer_v4.get("segments")) and all(str(seg.get("speaker")) == "2" for seg in _soccer_v4["segments"]))
         else "音声: VOICEVOX:ずんだもん"),
        # 出典は競技で変わる。サッカーの動画にMLBのAPI名が出ていては嘘になる。
        _voices_material['screen_source'] if kind == "soccer_voices" else "出典: ESPN・football-data.org（取得時にスコア照合）" if kind == "soccer_results" else SPORTS.get(sport, SPORTS["mlb"])["source"],
    ]

    # その回の主役を先に入れる。
    #
    # これまでタグは競技ごとの固定の並びと、日本人選手の名簿だけだった。
    # Pete Crow-Armstrong を1本まるごと扱った動画のタグに、
    # 大谷翔平・吉田正尚・村上宗隆が並んでいて、本人の名前がどこにも
    # 入っていない。「PCA MLB」で検索しても上位10本に出てこない。
    #
    # 検索から来た人は平均102秒見ている。Shortsフィードから来た人の
    # 21秒に対して5倍で、いちばん濃い流入がそこだった。
    tags = [t for t in subject_tags(kind, morning_mode, games, morning_players,
                                   profile_path, buzz_path) if ht.present(t, editorial_text)]
    if mlb_title_v2:
        tags = list(dict.fromkeys(mlb_search_terms + tags))
    tags += [t for t in public_hashtags if t not in tags]
    for x in SPORTS.get(sport, SPORTS["mlb"])["tags"]:
        if x not in tags:
            tags.append(x)
    if kind == "weekly":
        tags.append("週間まとめ")
    elif kind == "longform":
        # 検索から引かれるための言葉。フィードが無いぶん、ここが効く。
        # **中身に無い言葉は入れない。**数字の回に「海外の反応」を
        # 付けると、その語で来た人が違うものを見ることになる。
        tags += (["MLB 成績", "日本人選手",
                  ("ポストシーズン" if _rw.is_settled(_postseason_data())
                   else "進出争い"), "解説"]
                 if longform_mode == "numbers"
                 else ["海外の反応", "MLB 海外の反応", "コメント欄", "解説"])
    else:
        tags.append("Shorts")
    if kind == "morning" and morning_mode == "players":
        tags += [x for x in ("日本人選手", "MLB速報") if x not in tags]
        for p in morning_players or []:
            if p.get("name") and ht.present(p["name"], editorial_text) and p["name"] not in tags:
                tags.append(p["name"])
    if kind == "daily":
        for g in games:
            for name in g.get("jp_players") or []:
                if ht.present(name, editorial_text) and name not in tags:
                    tags.append(name)

    if _title_v2_data is not None:
        _full_names = soccer_title_v2.metadata_names(_title_v2_data, results=kind == 'soccer_results')
        if _full_names:
            lines.insert(1, '選手名：'+'・'.join(_full_names))
            tags = _full_names+[t for t in tags if t not in _full_names]

    if series_main:
        try:
            import series as _series
            head = _series.description_head(series_main, _series.load_store(), _series.load_slugs())
            if head:
                lines = lines[:1] + head[:-1] + lines[1:]
        except Exception as e:                      # noqa: BLE001
            print(f"[warn] シリーズの一覧の行を足せません: {e}")
    if kind == 'morning' and morning_mode in ('press','voices') and _content_narration.get('opening_check',{}).get('passed') and _content_narration.get('title'):
        title = _content_narration['title']
    return {
        "snippet": {
            "title": title,
            "description": solo_host.credit(video_titles.description_head("\n".join(lines)), _json_or_empty(narration_path).get('segments', []))[:5000],
            # 上限は500文字。15本に絞っていたが、主役の名前を前に置くように
            # したので、そのぶん後ろの一般語が押し出されていた。
            "tags": _fit_tags(tags),
            "categoryId": CATEGORY_SPORTS,
            # 動画本編の言語と、タイトル・説明の言語。
            # 未設定だとYouTube側で「選択」のままになり、
            # 字幕の自動生成や検索での扱いが不利になる。
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        }
    }


def with_art_credit(text: str) -> str:
    """ずんだもん・めたんの声の表記がある説明欄に、立ち絵の作者を1行足す。"""
    if '坂本アヒル' in text or 'VOICEVOX' not in text:
        return text
    rows = text.split('\n')
    at = next((i for i, row in enumerate(rows) if 'VOICEVOX' in row and ('ずんだもん' in row or 'めたん' in row)), None)
    if at is None:
        return text
    rows.insert(at+1, '立ち絵: 坂本アヒル')
    return '\n'.join(rows)


def club_display_description(text: str) -> str:
    """説明欄のクラブの古い書き方（「アストン・ヴィラ」など）を表示名に。表は notability_engine の1か所。"""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    import club_display_names
    return club_display_names.display_text(text, include_short=True)[:5000]


def workflow_upload_result(uploaded):
    path=os.environ.get('GITHUB_OUTPUT')
    if path:
        with open(path,'a',encoding='utf8') as output:
            output.write('uploaded='+('true' if uploaded else 'false')+'\n')


def require_upload_gate(video, narration, description, kind):
    from voice_manifest import write_json

    status, reasons = upload_gate.check(video, narration, description, kind)
    hold = video.with_suffix('.upload-hold.json')
    if status or hold.is_file():
        try:
            write_json(hold, dict(
                status='held' if status else 'passed', kind=kind,
                checked_at=datetime.now(timezone.utc).isoformat(),
                run_id=os.getenv('GITHUB_RUN_ID', ''),
                run_attempt=os.getenv('GITHUB_RUN_ATTEMPT', ''),
                reason='投稿前検査による保留・アップロード未実行' if status else '',
                reasons=reasons,
            ))
        except OSError:
            print(f'[warn] 投稿前検査の保留記録を保存できません（{hold}）', file=sys.stderr)
    if status:
        for reason in reasons:
            print(f'[error] 投稿前検査 [{kind}] {reason}', file=sys.stderr)
        raise SystemExit(1)

TOPIC_KINDS = ('soccer_national_topic', 'soccer_analysis_topic', 'soccer_club_topic', 'mlb_market_topic', 'soccer_stake')
REPLACEABLE_LONGS = ('soccer_player_long', 'story_long')  # 上田の台本（12/29）・三笘の読み（12/31）を直した時


def replacing_held(kind, already):
    """誤りで非公開にした話題の回を作り直す時だけ、旧動画のIDが記録と一致すれば上げ直す。

    11/25 サトテルの作り直しが「投稿済みのためスキップ」で成功扱いのまま終わった。
    """
    replaces = os.environ.get('COLLESPO_TOPIC_REPLACES', '').strip()
    recorded = f"{already.get('url', '')} {already.get('video_id', '')}"
    return kind in TOPIC_KINDS + REPLACEABLE_LONGS and bool(replaces) and replaces in recorded


def main():
    workflow_upload_result(False)
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="build/video/collespo_short.mp4")
    parser.add_argument("--games", default="notable_games.json")
    parser.add_argument("--kind", default="daily",
                        choices=["daily", "weekly", "asset", "verdict",
                                  "morning", "longform", "soccer_race", "soccer_leaders",
                                   "soccer_week", "soccer_results", "soccer_voices", "soccer_national", "soccer_national_topic", "soccer_analysis_topic", "soccer_club_topic", "mlb_market_topic", "player_story", "soccer_weekly", "soccer_national_long", "soccer_stake", "soccer_cup_long", "mlb_market_long", "long_highlight", "story_long", "soccer_player_long"],

                        help="daily=ショート / weekly=週次まとめ / "
                             "asset=資産動画 / verdict=答え合わせ / "
                             "morning=夕方の5本 / longform=対話の通常動画 / "
                             "soccer_race=欧州サッカーの順位争い")
    parser.add_argument("--topic", default="",
                        help="longform で題に出す主題(その日のハイライト)")
    parser.add_argument("--dialogue", default="",
                        help="longform の台本。コメントに出ている"
                             "日本人選手を題に使う")
    parser.add_argument("--recap", default="data/morning_recap.json",
                        help="--kind morning のときの成績データ")
    parser.add_argument("--profile", default="data/player_profile.json",
                        help="--morning-mode player のときの、今日の1人")
    parser.add_argument("--buzz", default="data/mlb_buzz.json",
                        help="--morning-mode voices のときの、"
                             "その日いちばん見られたハイライト")
    parser.add_argument("--morning-mode", default="players",
                        choices=["players", "player", "local", "press",
                                 "voices", "postseason", "all"],
                        help="夕方以降の枠を区別する。"
                             "players=成績 / postseason=進出争い / "
                             "voices=コメント欄 / press=現地の声")
    parser.add_argument("--asset-topic", default=None,
                        help="--kind asset のときのトピック名")
    default_narration = "public/narration.json"
    parser.add_argument("--narration",
                        help="タイトルの先頭に使うフックの取得元")
    parser.add_argument("--archive-dir", default="archive",
                        help="週次のタイトルに入れる期間の算出元")
    parser.add_argument("--thumbnail", default=None,
                        help="設定するカスタムサムネイル(PNG)")
    parser.add_argument("--force", action="store_true",
                        help="資産動画を投稿済みでも上げ直す")
    parser.add_argument("--video-date", default=None,
                        help="記録する回の日付。夕方枠の既定は材料の日本日付")
    parser.add_argument("--privacy", default="public",
                        choices=["private", "unlisted", "public"])
    parser.add_argument("--sport", default="mlb", choices=["mlb", "soccer"],
                        help="日次の競技。見出しとタグが変わる")
    parser.add_argument("--publish-at", default=None,
                        help="JSTの公開時刻 HH:MM またはタイムゾーン付きISO日時。指定すると予約投稿になる。"
                             "過ぎている場合はそのまま公開する")
    parser.add_argument("--check-only", action="store_true",
                        help="投稿の直前の検査まで通して、投稿はしない（前の晩の試し通し）")
    args = parser.parse_args()
    import design_lock
    design_lock.check()  # 旧い見た目の指定なら投稿しない（11/25・11/27 本人）
    narration_defaulted = args.narration is None
    if narration_defaulted:
        args.narration = default_narration
    import ui_voice_queue
    ui_voice_queue.configure(args)
    if args.kind in ('soccer_cup_long', 'mlb_market_long', 'long_highlight'):
        __import__('scheduled_longs').validate_upload(args)
    if args.kind == 'soccer_weekly':
        __import__('soccer_weekly_long').validate_upload(args)
    if args.kind in ('story_long', 'soccer_player_long'):
        __import__(args.kind).validate_upload(args)
    if args.kind == 'soccer_national_long':
        __import__('soccer_national_long').validate_upload(args)
    if args.kind == 'soccer_club_topic':
        __import__('soccer_club_topics').validate_upload(args)
    if args.kind in ('soccer_national_topic', 'soccer_analysis_topic', 'mlb_market_topic'):
        __import__('soccer_national_topics').validate_upload(args)
    if args.kind == 'soccer_stake':
        __import__('soccer_stake').validate_upload(args)
    if args.kind == 'soccer_national':
        import soccer_national
        if not soccer_national.enabled():
            print('[info] 日本代表の生成・公開は既定offです')
            return
        national_narration = _json_or_empty(args.narration)
        if soccer_national.check(national_narration) or not national_narration.get('national_material'):
            raise ValueError('日本代表の原稿・得点の照合に失敗しました')
        national_material = national_narration['national_material']
        if national_material != _json_or_empty(args.games) or national_material.get('sample'):
            raise ValueError('日本代表の材料が一致しないか、試作用です')
        from soccer_national_publish import validate as validate_national_reservation
        validate_national_reservation(national_material, datetime.now(timezone.utc))
        planned = soccer_national.instant(national_material['publish_at']).astimezone(soccer_national.JST).strftime('%H:%M')
        if args.publish_at != planned:
            raise ValueError('日本代表は選定した予約時刻を変更せず指定してください')
    if args.kind == 'player_story':
        if os.environ.get('COLLESPO_PLAYER_STORY') != 'on' or os.environ.get('PLAYER_STORY_PUBLISH') != 'true':
            print('[info] 選手の話題の回の生成・公開スイッチは既定オフです')
            return
        import player_story
        player_story.validate(_json_or_empty(args.narration), publish=True)

    if args.kind == 'asset' and (args.asset_topic or '').startswith('offseason_'):
        import offseason_news
        import generated_topics
        spec = generated_topics.get(args.asset_topic)
        if not offseason_news.enabled() or not offseason_news.available(spec):
            raise ValueError('オフの話題は既定停止、または当日の公式材料がありません')
        __import__('jp_future_series').validate_pending(spec, _json_or_empty('data/offseason_published.json'))
        if (spec.get('offseason') or {}).get('kind') == 'market':
            import offseason_market
            import player_publications
            import asset_policy
            ledgers = player_publications.load()
            at = resolve_publish_at(args.publish_at)
            offseason_market.validate_publication(spec,
                asset_policy.merge_records(ledgers[0].get('asset', {}), ledgers[1].get('assets', {})),
                datetime.fromisoformat(at.replace('Z', '+00:00')) if at else datetime.now(timezone.utc))
        narration = _json_or_empty(args.narration)
        errors = offseason_news.check(narration)
        if (not narration.get('offseason') or narration.get('offseason_sample') or errors
                or narration.get('offseason') != spec.get('offseason')):
            raise ValueError('オフの公式材料と原稿を確認できません: '+str(errors))

    video_path = pathlib.Path(args.video)
    if not video_path.exists():
        print(f"[info] {video_path} が無いため、アップロードをスキップします")
        return

    # 同じ資産動画を二重に上げない。作り直したい場合は --force で上書きできる。
    if args.kind == "asset" and not args.force:
        already = load_published().get(args.asset_topic or "")
        if already:
            print(f"[info] {args.asset_topic} は投稿済みのためスキップします "
                  f"({already.get('url')})")
            print("       作り直して上げ直す場合は --force を付けてください")
            return

    # 日付ものも二重に上げない。
    #
    # 資産動画にはこの守りがあったが、日次と夕方の3本には無かった。
    # ワークフローが2度走った日に、同じ内容の動画が3種類とも2本ずつ
    # チャンネルに並んだ。記録は上書きされるので、片方はサイトからも
    # 辿れないまま残る。定刻の実行と手動の実行が重なるのは普通に起きる。
    #
    # **そのとき daily と morning しか直さなかった。**
    # 9/7、成績の回を手で出し直したところ、その完走を合図にしている
    # 長編が続けて走り、その日2本目の長編が公開された
    # (20:30 u1Sc2jSldv0 と 22:05 yGqyZ_OjXKI)。記録は後から上書き
    # されるので、先の1本はサイトからも辿れない。
    # 週次と答え合わせも同じ形で、まだ守られていなかった。
    #
    # 日付で引ける枠は全部ここで止める。資産動画は日付ではなく
    # 話題で引くので、上の分岐がそのまま受け持つ。
    date_key = material_date_key(args.kind, args.sport, _json_or_empty(args.games), args.video_date,
                                 _json_or_empty(args.recap) if args.kind == 'morning' else None)
    if args.kind in ('soccer_national_topic', 'soccer_analysis_topic', 'soccer_club_topic', 'mlb_market_topic', 'soccer_stake'):
        date_key = _json_or_empty(args.narration)['topic_key']
    rec_kind = record_kind(args.kind, args.morning_mode, args.sport)
    if args.kind == 'morning' and args.publish_at and 'T' not in args.publish_at:
        from publication_clock import edition_publish_at
        args.publish_at = edition_publish_at(date_key, args.publish_at)
    if args.kind in DATED_KINDS and not args.force:
        already = published_video(rec_kind, date_key)
        if already and not replacing_held(args.kind, already):
            print(f"[info] {rec_kind} の {date_key} は投稿済みのため"
                  f"スキップします ({already.get('url')})")
            print("       上げ直す場合は --force を付けてください")
            return

    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    if not args.check_only and not (client_id and client_secret and refresh_token):
        print("[info] YouTube認証情報が未設定のため、アップロードをスキップします")
        return

    from soccer_scorer_recheck import KINDS as scorer_kinds, snapshot as scorer_snapshot
    scorer_fields = {}
    if rec_kind in scorer_kinds and rec_kind != 'soccer_week':
        scorer_fields['soccer_scorer_snapshot'] = scorer_snapshot(rec_kind, _json_or_empty(args.games))

    # scopes は渡さない。
    #
    # 渡すと更新要求に scope が乗り、付与済みと一致しない場合に
    # Googleが invalid_scope を返す。トークンを youtube.upload だけで
    # 取っていた間は一致していたので通っていたが、再生リスト用に
    # youtube を足した時点で一致しなくなり、投稿まで巻き添えになる。
    # 権限はトークン側に記録されているので、こちらから送る必要は無い。
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
    )

    if args.kind == "asset":
        # 資産動画は試合データを一切参照しない(日付に依存しないため)
        topic = args.asset_topic or "mlb_abbr"
        if topic.startswith('season_insight_'):
            from phase2_shorts import check, season_metadata, SEASON
            narration = _json_or_empty(args.narration)
            if narration.get('program') != SEASON or narration.get('topic') != topic or check(narration):
                raise ValueError('台本と在庫の材料が一致しません')
            body = season_metadata(narration)
        elif topic.startswith('offseason_'):
            narration = _json_or_empty(args.narration)
            import host_split
            receipt = host_split.read(host_split.video_receipt(args.video))
            if receipt.get('voice_resolution'):
                import hashlib
                narration = __import__('offseason_public').saved_voice(
                    narration, receipt, hashlib.sha256(pathlib.Path(args.video).read_bytes()).hexdigest())
            body = build_asset_metadata(topic, narration=narration)
        else:
            body = build_asset_metadata(topic)
    else:
        date_label = ""
        try:
            data = json.loads(pathlib.Path(args.games).read_text(encoding="utf-8"))
            # 長編「選手1人の深掘り」の材料では games が出場試合の数（12/25 投稿の直前で落ちた）
            games = data.get("games")
            g = [x for x in games if x.get("is_notable")] if isinstance(games, list) else []
            if g:
                date_label = (g[0].get("start_time_jst") or "").split(" ")[0]
        except (json.JSONDecodeError, OSError):
            pass

        # 週次ワークフローには notable_games.json が存在しない(あれは日次側が
        # その日に作るもの)。そのままだとタイトルから日付が丸ごと落ちるので、
        # 動画と同じ週の範囲をアーカイブから求める。
        #
        # 答え合わせショート(verdict)は同じ週を扱うのに、ここが weekly だけを
        # 見ていた。そのため題名の日付が空になり、
        # 「注目した試合、どうなった？｜ 先週の答え合わせ」と空白だけが残っていた。
        if args.kind in ("weekly", "verdict") and not date_label:
            try:
                import weekly_stats as ws

                week = ws.load_week(pathlib.Path(args.archive_dir))
                if week:
                    date_label = (f"{week[0][0][5:].replace('-', '/')}〜"
                                  f"{week[-1][0][5:].replace('-', '/')}")
            except Exception as e:
                print(f"[warn] 週の範囲を求められませんでした: {e}", file=sys.stderr)

        morning_players = []
        if args.kind == "morning":
            try:
                rec = json.loads(pathlib.Path(args.recap).read_text(encoding="utf-8"))
                morning_players = rec.get("players") or []
                # 投稿済みの照合と同じ公開日を題へ渡す。米国試合日と混ぜない。
                d = date_key
                if d:
                    from datetime import datetime as _dt
                    _p = _dt.strptime(d, "%Y-%m-%d")
                    date_label = f"{_p.month}月{_p.day}日"
            except (json.JSONDecodeError, OSError, ValueError) as e:
                print(f"[warn] 成績データを読めませんでした: {e}", file=sys.stderr)

        # コメントに日本人選手が出ていたら、題の先頭に置く。
        # 28日間の実測で、名前が題にある動画は再生2.8倍・登録12人 vs 0人。
        jp_names, jp_team, jp_team_name = [], [], ""
        longform_mode = "voices"
        longform_subject = ""
        if args.dialogue:
            try:
                _d = json.loads(pathlib.Path(args.dialogue).read_text(
                    encoding="utf-8"))
                jp_names = _d.get("jp") or []
                # コメントには出ていないが、その球団にいる日本人選手。
                jp_team = _d.get("jp_team") or []
                jp_team_name = _d.get("jp_team_name") or ""
                # **題と中身を合わせるため、主題も台本から読む。**
                # 数字の回に「海外の反応」と書くと、コメント欄を
                # 読んでいないのに読んだことになる。
                longform_mode = _d.get("mode") or "voices"
                longform_subject = _d.get("title") or ""
            except (OSError, json.JSONDecodeError) as e:
                print(f"[info] 台本から日本人選手を読めません({e})")
        body = build_metadata(args.games, date_label, args.kind,
                              args.narration, args.archive_dir, morning_players,
                              args.morning_mode, args.sport, args.buzz,
                              args.profile, args.topic,
                              jp_names=jp_names, jp_team=jp_team,
                              jp_team_name=jp_team_name,
                              longform_mode=longform_mode,
                              longform_subject=longform_subject)
    # 説明欄のクラブ名は表示名の表（帯と同じ1か所）を通す。古い書き方を残さない（Opus-32）。
    # 題は Opus-33 で同じ関数を通す。
    if _json_or_empty(args.narration).get('offseason', {}).get('series_number'):
        body['snippet']['description'] += '\n' + (__import__('offseason_market').DESCRIPTION if _json_or_empty(args.narration)['offseason'].get('kind') == 'market' else __import__('jp_future_series').DESCRIPTION)
    body["snippet"]["description"] = __import__('fan_privacy').description(club_display_description(body["snippet"]["description"]))
    # 登録の導線を最初の段落の後に1行（11/25 点検：どの型の説明欄にも登録のリンクが無かった）。
    body["snippet"]["description"] = __import__('channel_follow').with_subscribe(body["snippet"]["description"])
    # BGM が Gemini（Lyria）製なら表記を足す（11/20、Morning_Tea を全部の既定に）。
    body["snippet"]["description"] = with_art_credit(body["snippet"]["description"])
    body["snippet"]["description"] = __import__('sound_mix').with_bgm_credit(body["snippet"]["description"])
    import match_ground
    synthetic = match_ground.used(_json_or_empty(args.narration), match_ground.soccer_short(args.kind, args.sport))
    if synthetic:
        body["snippet"]["description"] = body["snippet"]["description"].rstrip()[:4900] + '\n' + match_ground.NOTE
    # publishAt は privacyStatus が private のときだけ有効。
    # public のまま渡すと予約は無視され、その場で公開される。
    source_topics = None
    if rec_kind in ('morning_voices', 'morning_press'):
        import morning_topics
        document = _json_or_empty(args.narration)
        if document.get('edition_date') and document['edition_date'] != date_key:
            raise SystemExit('保存原稿と投稿する回の日付が一致しません')
        source_topics = document.get('source_topics') or [
            morning_topics.evidence({'title': body['snippet']['title']})]
        # 同じ回の訂正版は許し、別の日・別枠の再使用を止める。
        if morning_topics.repeated_for_upload(source_topics, rec_kind, date_key):
            morning_topics.record_skip(rec_kind, date_key, '投稿直前の再照合で直近7日の題材と重複')
            raise SystemExit('直近7日に公開した題材と重なるため投稿を見送りました')
    publish_at = resolve_publish_at(args.publish_at)
    import hook_ab
    experiment = hook_ab.publication(args.video, publish_at)
    import outro_next
    outro_record = outro_next.publication(args.video, hook_ab.publication_day(publish_at), _json_or_empty(args.narration))
    if outro_record:
        experiment = dict(experiment or {}, **outro_record)
    body["status"] = {
        "privacyStatus": "private" if publish_at else args.privacy,
        "selfDeclaredMadeForKids": False,
        # 「AIの使用」の申告。ここで問われているのは、実在の人物が実際には
        # していない発言・行動をしているように見せたり、実際の映像を改変したり
        # といった「誤解を招く合成コンテンツ」かどうか。
        # 多くの回はテキストと図形をプログラムで描いた情報グラフィックなので false。
        # 背景に架空の試合の写実的な映像（match_ground）を使う回だけ true（12/22）。
        "containsSyntheticMedia": synthetic,
    }
    if args.kind in ('soccer_cup_long', 'mlb_market_long', 'long_highlight') and not publish_at:
        raise ValueError('未来の予約時刻を確認できません')
    if publish_at:
        body["status"]["publishAt"] = publish_at

    import player_publications as player_pubs
    # 複数選手の比較・所属回は予約する時点でも全員を再照合する。
    if args.kind == 'soccer_results':
        result_games = _json_or_empty(args.games).get('games', [])
        experiment = dict(experiment or {}, event_ids=[str(game['id']) for game in result_games])
    if args.kind == 'asset' and args.asset_topic:
        import jp_assets
        spec = __import__('generated_topics').get(args.asset_topic)
        guarded = args.asset_topic.startswith(('season_compare_', 'season_momentum_rs2026_',
                   'season_insight_', 'season_best_', 'season_month_', 'season_vs_', 'season_streak_', 'season_home_', 'season_win_', 'season_daynight_', 'season_half_')) or args.asset_topic == 'season_game_823818'
        if guarded and not spec:
            print('[info] 日本人資産の材料が無いため公開を見送ります')
            return
        if guarded or spec.get('stock_kind') in ('compare', 'momentum', 'game'):
            if not __import__('asset_policy').selectable(args.asset_topic, spec):
                print('[info] 日本人資産の選択条件を満たさないため公開を見送ります')
                return
            at = datetime.fromisoformat(publish_at.replace('Z', '+00:00')) if publish_at else datetime.now(timezone.utc)
            if not jp_assets.publication_available(args.asset_topic, spec, jp_assets.publication_ledgers(), at):
                print('[info] 公開済み・選手の公開間隔・公開日の型または本数上限のため見送ります')
                return
            experiment = dict(experiment or {}, player_ids=sorted(jp_assets.ids(args.asset_topic, spec)))
            if publish_at:
                experiment['publish_at'] = publish_at
    player_kind = 'player_story' if args.kind == 'player_story' else 'season_player' if args.kind == 'asset' and (args.asset_topic or '').startswith('season_player_') and player_pubs.topic_id(args.asset_topic) else None
    if player_kind:
        player_id = (player_pubs.identity(_json_or_empty(args.narration)['player']) if player_kind == 'player_story'
                     else player_pubs.topic_id(args.asset_topic))
        at = datetime.fromisoformat(publish_at.replace('Z', '+00:00')) if publish_at else datetime.now(timezone.utc)
        player_record = player_pubs.publication(player_id, player_kind, at)
        if player_record is None:
            print('[info] 同じMLB選手の別枠が7日以内にあるため公開を見送ります')
            return
        if publish_at:
            player_record['publish_at'] = publish_at
        experiment = dict(experiment or {}, **player_record)

    # 即時の非公開確認は公開対象外。予約はprivateで送る場合も公開前検査が必要。
    if args.kind == 'soccer_national':
        national_data = _json_or_empty(args.narration)['national_material']
        experiment = dict(experiment or {}, national_mode=national_data['mode'],
                          national_squad_page=national_data.get('page'),
                          national_event_id=(national_data.get('game') or {}).get('id'))
    if args.kind not in LANDSCAPE_KINDS and (args.privacy != 'private' or publish_at):
        import short_content
        quality = short_content.validate_upload(video_path)
        experiment = dict(experiment or {}, **short_content.publication_fields(quality))

    import opening_alignment
    audit_narration = args.dialogue if args.kind == 'longform' and args.dialogue else args.narration
    opening_alignment.before_upload(body['snippet']['title'], audit_narration, video_path, rec_kind,
        prefer_adjacent=audit_narration == default_narration,
        asset_topic=(args.asset_topic or 'mlb_abbr') if args.kind == 'asset' else None)
    gate_narration = pathlib.Path(audit_narration)
    if narration_defaulted and audit_narration == default_narration:
        adjacent = video_path.parent / 'narration.json'
        if adjacent.is_file() or args.kind != 'daily':
            gate_narration = adjacent
    require_upload_gate(video_path, gate_narration, body['snippet']['description'], rec_kind)
    if args.check_only:
        print(f"[info] 試し通し：投稿の直前まで通りました（題 {body['snippet']['title']}）。投稿はしていません")
        return
    try:
        youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
        if args.kind == 'long_highlight':
            __import__('scheduled_longs').confirm_public(youtube, _json_or_empty(args.narration)['long_video_id'])
        response = insert_with_retry(youtube, body, video_path)
        vid = response.get("id")
        print(f"[info] アップロードしました: https://youtu.be/{vid}")
        print(f"[info] タイトル: {body['snippet']['title']}")
        print(f"[info] 公開設定: {args.privacy}")

        # サムネイルは動画の登録が終わってからでないと設定できない。
        # ここで失敗しても動画自体は上がっているので、警告に留める。
        thumb = pathlib.Path(args.thumbnail) if args.thumbnail else None
        if thumb and thumb.exists() and vid:
            set_thumbnail(youtube, thumb, vid,
                          record_kind(args.kind, args.morning_mode, args.sport),
                          body["snippet"]["title"])
        elif thumb:
            print(f"[info] サムネイル画像が無いためスキップします: {thumb}")

        if args.kind == "asset" and vid:
            record_published(args.asset_topic or "mlb_abbr", vid, args.privacy, experiment=experiment)
            import host_split
            tracking = host_split.publication(args.video, args.narration)
            if tracking or experiment:
                record_video('asset', args.asset_topic or 'mlb_abbr', vid, body['snippet']['title'],
                             publish_at=publish_at, host_tracking=tracking, privacy=args.privacy, experiment=experiment)
        elif vid:
            # 日付ものは、アーカイブページから辿れるよう日付で記録する。
            # キーはUTC日付にする。archive/YYYY-MM-DD.json と同じ決め方なので、
            # そのままアーカイブページと突き合わせられる。
            # 区分と日付は投稿前の重複判定で決めたものをそのまま使う。
            # ここで組み立て直すと、片方だけ直したときにすれ違う。
            key, rec_kind = date_key, record_kind(
                args.kind, args.morning_mode, args.sport)
            preview_binding=None
            if rec_kind=='daily':
                import mlb_forecast
                if mlb_forecast.enabled():
                    preview_binding=mlb_forecast.binding(_json_or_empty(args.narration))
            if rec_kind=='daily_soccer':
                import soccer_preview_history
                try:
                    preview_binding=soccer_preview_history.binding(_json_or_empty(args.games),_json_or_empty(args.narration))
                except (OSError,ValueError,TypeError):
                    print('[omit] 予告の材料/原稿hashを記録できません')
            record_video(rec_kind, key, vid, body["snippet"]["title"],
                         publish_at=publish_at,preview_binding=preview_binding,
                         host_tracking=__import__('host_split').publication(args.video, args.narration), privacy=args.privacy,
                         experiment=experiment, source_topics=source_topics, **scorer_fields)
            if args.kind == 'soccer_club_topic':
                __import__('soccer_club_topics').record_published(
                    _json_or_empty(args.narration), vid, args.publish_at)
            if args.kind in ('soccer_national_topic', 'soccer_analysis_topic', 'mlb_market_topic'):
                __import__('soccer_national_topics').record_published(
                    _json_or_empty(args.narration), vid, args.publish_at)
            if args.kind in ('soccer_cup_long', 'mlb_market_long'):
                __import__('scheduled_longs').remember(_json_or_empty(args.narration), vid)
            if args.kind == 'soccer_stake':
                __import__('soccer_stake').record_published(_json_or_empty(args.narration), vid, args.publish_at)
            workflow_upload_result(True)
            # 長編を上げたら、同じ日のコメント欄ショートから繋ぐ。
            # ショートにはフィードがあるが、長編には無い。
            # 人が来ているほうから、来ていないほうへ道を作る。
            if args.kind == "longform" and args.privacy == "public":
                print("[info] 導線: "
                      + link_short_to_longform(youtube, key, vid))
    except Exception as e:
        # アップロードに失敗しても、通知やサイト更新は既に済んでいるので
        # ワークフロー全体を落とさない
        print(f"[warn] アップロードに失敗しました: {e}", file=sys.stderr)


# 一時的な失敗は、少し待ってやり直す（3回まで）。
# 10/8、20:00 の PS の回が「410 Gone」（アップロードの受け口が切れた）で1回だけ落ち、
# 同じ実行の失敗扱いで長編（後続）まで止まった。410 と 5xx は送り直せば通ることが多い。
# 受け口が切れた・サーバー側の失敗のときは動画は作られていないので、二重にはならない。
RETRY_STATUS = {410, 500, 502, 503, 504}


def set_thumbnail(youtube, thumb, vid, kind, title):
    """投稿後の失敗は警告に留め、枠切れの画像だけ保存する。"""
    try:
        youtube.thumbnails().set(
            videoId=vid,
            media_body=MediaFileUpload(str(thumb), mimetype="image/png"),
        ).execute()
        print(f"[info] サムネイルを設定しました: {thumb}")
    except Exception as error:
        import thumbnail_pending
        try:
            if thumbnail_pending.remember(error, thumb, vid, kind, title):
                print("[warn] サムネイルを夜の付け直し用に保存しました", file=sys.stderr)
        except (OSError, ValueError, TypeError) as pending_error:
            print(f"[warn] サムネイルの付け直し記録を保存できません: "
                  f"{type(pending_error).__name__}", file=sys.stderr)
        print(f"[warn] サムネイルの設定に失敗しました: {error}", file=sys.stderr)
        print("       YouTubeアカウントの電話番号確認が済んでいるか"
              "確認してください(未確認だとカスタムサムネイルは使えません)", file=sys.stderr)


def insert_with_retry(youtube, body, video_path, waits=(15, 45)):
    import time
    import localize_videos
    from googleapiclient.errors import HttpError
    body = localize_videos.prepare_upload(body)
    for attempt in range(len(waits) + 1):
        media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True,
                                mimetype="video/mp4")
        try:
            return youtube.videos().insert(
                part=localize_videos.upload_parts(body), body=body, media_body=media).execute()
        except HttpError as e:
            status = getattr(getattr(e, "resp", None), "status", None)
            if int(status or 0) not in RETRY_STATUS or attempt == len(waits):
                raise
            print(f"[warn] アップロードが一時的に失敗しました（{status}）。"
                  f"{waits[attempt]}秒後にやり直します（{attempt + 2}回目）", file=sys.stderr)
            time.sleep(waits[attempt])


if __name__ == "__main__":
    main()
