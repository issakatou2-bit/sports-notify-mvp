#!/usr/bin/env python3
"""役割ごとのモデルと設定が、API に受け付けられるかを1回ずつ確かめる（手動の道具、費用は1回1セント未満）。

python scripts/llm_smoke.py  → 各役割に短い問いを投げ、モデル・止まった理由・文字・トークン数を表示する。
1つでも失敗・空の返事なら終了コード1。
python scripts/llm_smoke.py --compare claude-sonnet-5-6  → 今のモデルと並べて同じ問いに答えさせる（切り替える前の見本、数セント）。
"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm_models  # noqa: E402

QUESTION = {
    "review": "次の原稿に、数字の明らかな矛盾があれば1行で指摘し、無ければ「なし」とだけ答えて。\n原稿：ドジャースはリーグ優勝決定シリーズ（7戦制）でブリュワーズに0勝1敗。次は明日、第2戦。",
    "board": "再生数 120・340・90 の3本の中央値を数字だけで答えて。",
    "translate": "次の英語を自然な日本語1文に訳して：The crowd went wild after Ohtani's homer.",
    "narration": "「大谷翔平が今日2安打」を、ニュースの読み上げ風の1文にして。",
    "localize": "次の日本語の題を英語の YouTube の題にして：大谷翔平、今日の成績まとめ",
    "topic": "次の動画の題を日本語のひと言（15字以内）に：Shohei Ohtani crushes a 450-foot homer!",
}

# 切り替えの前に見比べる、実際の仕事に近い問い。
SAMPLES = {
    "translate": ["サッカーのファンの投稿を、日本語の話し言葉で1文に訳して。発言者は観客で、選手ではない。\nKubo cooked him so bad the fullback asked for the bill",
                  "番記者の投稿を日本語1文に訳して。\nSuzuki has been terrific with his feet all night, but that near-post one is on him.",
                  "次の投稿を日本語1文に訳して。\nThey’re paying $30M a year for a guy who K’s 200 times? Sure, but he’ll hit 40 bombs."],
    "narration": ["次の材料だけを使い、サッカーのショート動画の原稿を3文で書いて。数字は変えない。\nリバプール 2-1 トットナム。遠藤航は後半30分から出場。リバプールは3連勝で4位。",
                  "次の材料だけを使い、野球のショート動画の原稿を3文で書いて。\n大谷翔平 5打数3安打1本塁打2打点。ドジャースは6-3で勝利し地区優勝まであと2。"],
    "localize": ["次の題を、海外のサッカーファンが検索しそうな英語の YouTube の題にして。1つだけ。\n久保建英 枠内シュート率はチーム1位 それでもゴールは2つ",
                 "次の説明文を自然な英語にして。\n上田綺世のシュートを、枠に飛んだ数とゴールの数で読みます。数字は12月20日時点です。"],
    "review": ["次の原稿の事実の矛盾だけを1行で指摘し、無ければ「なし」とだけ答えて。\n材料：マンU 18位、勝点14。17位は勝点16。\n原稿：マンUは18位。残留圏の17位とは勝点3差。",
               "次の原稿の事実の矛盾だけを1行で指摘し、無ければ「なし」とだけ答えて。\n材料：7戦制のシリーズで2勝1敗。\n原稿：あと2勝でワールドシリーズ進出。"],
}


def compare(client, other):
    """今のモデルと other を同じ問いで並べる。順番・速さ・トークン数・金額も出す。"""
    import token_log
    total = 0
    for role, questions in SAMPLES.items():
        for q in questions:
            print(f"\n■ {role}：{q}")
            for name in (llm_models.ROLES[role]["model"], other):
                os.environ[f"COLLESPO_LLM_{role.upper()}"] = name
                began = time.monotonic()
                resp = client.messages.create(messages=[{"role": "user", "content": q}], **llm_models.params(role, 600))
                price = token_log.PRICES[name]
                cost = (resp.usage.input_tokens*price["in"]+resp.usage.output_tokens*price["out"])/1e6
                total += cost
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
                print(f"[{name}] {time.monotonic()-began:.1f}秒 出力{resp.usage.output_tokens} ${cost:.4f} {resp.stop_reason}\n{text}")
    print(f"\n合計 ${total:.3f}")


def main():
    import anthropic
    args = argparse.ArgumentParser()
    args.add_argument("--compare", default="")
    args = args.parse_args()
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    if args.compare:
        compare(client, args.compare)
        return 0
    ok = True
    for role in llm_models.ROLES:
        params = llm_models.params(role, 400)
        try:
            resp = client.messages.create(messages=[{"role": "user", "content": QUESTION[role]}], **params)
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            good = bool(text) and resp.stop_reason == "end_turn"
            print(f"{'ok' if good else 'NG'}  {role:9s} {resp.model} 止まった理由={resp.stop_reason} "
                  f"入力{resp.usage.input_tokens} 出力{resp.usage.output_tokens} → {text[:80]}")
        except Exception as e:  # noqa: BLE001
            good = False
            print(f"NG  {role:9s} {params['model']} {type(e).__name__}: {str(e)[:200]}")
        ok = ok and good
    print("ALL OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
