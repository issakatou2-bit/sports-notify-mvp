#!/usr/bin/env python3
"""読み上げに BGM と効果音を重ねる（numpy だけ。Actions でも動く）。

なぜ要るのか:
  10/6、本人「BGMもいい感じだけど主張しすぎない感じにしたい」「効果音は画面の動きに連動」。
  - BGM は声より十分小さく（既定 -20dB）、声が出ている間はさらに下げる（ダッキング）。
  - 効果音は画面の動きの時刻（cues）に置く。声よりは小さく、BGM よりは大きく。
  - 最後に全体の山が 0.95 を超えないように丸める。

使い方:
  mixed = sound_mix.mix(voice, bgm=bgm_loop, cues=[(秒, "swish", "a", 音量), ...])
"""
import itertools
import pathlib

import numpy as np

import sfx

SR = sfx.SR


def _rms(x):
    return float(np.sqrt(np.mean(np.square(x)))) + 1e-9


def loop_to(x: np.ndarray, n: int) -> np.ndarray:
    """ループ素材を n サンプルまで繰り返す。"""
    if len(x) >= n:
        return x[:n].copy()
    reps = int(np.ceil(n / len(x)))
    return np.tile(x, reps)[:n]


def voice_envelope(voice: np.ndarray, win: float = 0.12, attack: float = 0.05, release: float = 0.45) -> np.ndarray:
    """声の有無（0〜1）。立ち上がりは速く、戻りはゆっくり（BGMが急に戻らないように）。"""
    hop = int(0.01 * SR)                                   # 10ms ごとに見る
    frames = len(voice) // hop + 1
    pad = np.zeros(frames * hop)
    pad[:len(voice)] = voice
    power = np.sqrt(np.mean(np.square(pad.reshape(frames, hop)), axis=1))
    w = max(1, int(win / 0.01))
    power = np.convolve(power, np.ones(w) / w, mode="same")
    on = (power > 0.25 * _rms(voice)).astype(float)
    up, down = 0.01 / attack, 0.01 / release
    env = np.zeros(frames)
    level = 0.0
    for i, v in enumerate(on):
        level = min(v, level + up) if v > level else max(v, level - down)
        env[i] = level
    return np.interp(np.arange(len(voice)), np.arange(frames) * hop, env)


def duck_gain(voice: np.ndarray, duck_db: float = -6.0) -> np.ndarray:
    env = voice_envelope(voice)
    return 10 ** (duck_db * env / 20)


# BGM の大きさ（声の平均からの差）。10/7深夜 本人「声と重ねた版、BGM小さすぎない？」で
# -20dB（声の間は -6dB）から上げた。
BGM_DB, DUCK_DB = -15.0, -5.0
# 曲の終わり方。テープが止まるように終わる曲は、動画の最後に合わせて止める（ループの途中で止めない）。
# 10/7深夜 本人「最後のテープが切れるみたいな終わり方、ショートの終わりに合わせたい」。
TAPESTOP_BGM = {"slide808"}
# 既定のBGM（assets/bgm/<名前>.mp3）。全部の枠がここを見る（COLLESPO_BGM で上書き）。
# 10/7深夜 本人「808・演出もり 第2版（ピアノ入り）これいいね。…ペダル踏んで終わるやつでいこう」。
# 11/20 本人「BGMはGemini生成のやつを使って」→ 聞き比べで「Morning_Teaがしっくり」「Morning_Tea基本でいい」。
# 本人が Google Gemini で作った Morning_Tea の声の無い 0:15〜0:46（125BPM・16小節＝30.72秒）を1周にした物。
DEFAULT_BGM = "morning_tea"
# Gemini（Lyria）で作った曲は説明欄に表記する（APSC と同じ書き方）。
LYRIA_BGM = {"morning_tea", "briefing", "thinking", "outlook"}
BGM_CREDIT = "BGM：Google Gemini（Lyria）で作成"
BGM_DIR = pathlib.Path(__file__).resolve().parents[1] / "assets" / "bgm"


def with_bgm_credit(text: str, name: str = None, limit: int = 5000) -> str:
    """使う曲が Gemini（Lyria）製なら、説明欄の最後に表記を1行足す（二重には足さない）。"""
    if bgm_path(name).stem not in LYRIA_BGM or BGM_CREDIT in text:
        return text
    return text.rstrip()[:limit - len(BGM_CREDIT) - 1] + chr(10) + BGM_CREDIT


def bgm_path(name: str = None) -> pathlib.Path:
    """使う曲のファイル。名前を渡さなければ COLLESPO_BGM、それも無ければ DEFAULT_BGM。"""
    import os
    return BGM_DIR / f"{name or os.environ.get('COLLESPO_BGM') or DEFAULT_BGM}.mp3"


def tape_stop(seg: np.ndarray) -> np.ndarray:
    """テープが止まるように、速さと音程が下がっていく（ステレオ）。"""
    n = len(seg)
    speed = np.linspace(1.0, 0.0, n) ** 0.7
    pos = np.clip(np.cumsum(speed), 0, n - 1)
    out = np.stack([np.interp(pos, np.arange(n), seg[:, c]) for c in range(2)], axis=1)
    return out * np.linspace(1, 0.15, n)[:, None]


def mix(voice: np.ndarray, bgm: np.ndarray = None, cues=(), bgm_db: float = BGM_DB, duck_db: float = DUCK_DB,
        sfx_db: float = -9.0, fade: float = 1.2, ending: str = "fade", end_sec: float = 0.9,
        bgm_end: np.ndarray = None) -> np.ndarray:
    """voice（モノラル）に BGM（モノラル/ステレオ）と効果音を重ね、ステレオで返す。

    bgm_db・sfx_db は声の平均の大きさからの差。cues は (秒, 種類, 案, 追加の音量dB)。
    ending="tapestop" なら、BGM の最後の end_sec 秒をテープが止まるように終える（動画の終わりに合う）。
    """
    n = len(voice)
    ref = _rms(voice)
    out = np.stack([voice, voice], axis=1)
    if bgm is not None:
        b = bgm if bgm.ndim == 2 else np.stack([bgm, bgm], axis=1)
        b = np.stack([loop_to(b[:, 0], n), loop_to(b[:, 1], n)], axis=1)
        b = b / _rms(b) * ref * 10 ** (bgm_db / 20)
        g = duck_gain(voice, duck_db)
        f = np.ones(n)
        if bgm_end is not None:
            # 終わりの和音（ペダルで余韻）を動画の最後に置き、その手前でループを0.8秒で消す
            e = bgm_end if bgm_end.ndim == 2 else np.stack([bgm_end, bgm_end], axis=1)
            e = e[:n // 2]
            scale = ref * 10 ** (bgm_db / 20) / (_rms(bgm) + 1e-9)
            a = n - len(e)
            x = int(0.8 * SR)
            f[a:] = 0.0
            f[max(0, a - x):a] = np.linspace(1, 0, min(x, a))
            tail = np.zeros_like(b)
            tail[a:] = e * scale
            out += tail * g[:, None]
        elif ending == "tapestop":
            k = min(n // 2, int(end_sec * SR))
            b[-k:] = tape_stop(b[-k:])
        else:
            k = min(n // 2, int(fade * SR))
            f[-k:] = np.linspace(1, 0, k)
        out += b * (g * f)[:, None]
    if cues:
        t = np.zeros(n)
        for at, kind, variant, db in cues:
            s = sfx.make(kind, variant)
            sfx.place(t, s / (np.max(np.abs(s)) + 1e-9), at, 10 ** (db / 20))
        out += np.stack([t, t], axis=1) * ref * 10 ** (sfx_db / 20) * 4
    pk = np.max(np.abs(out))
    if pk > 0.95:
        out = out / pk * 0.95
    return out


def _read_wav(path):
    import wave
    with wave.open(str(path), "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    x = np.frombuffer(raw, dtype={1: np.uint8, 2: np.int16, 4: np.int32}[sw]).astype(np.float64)
    x = (x - 128) / 128 if sw == 1 else x / float(2 ** (8 * sw - 1))
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        x = np.interp(np.arange(int(len(x) * SR / sr)) * sr / SR, np.arange(len(x)), x)
    return x


def _decode(path):
    """mp3 などを ffmpeg で 44100Hz・ステレオに。"""
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "2", "-ar", str(SR), "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float64).reshape(-1, 2) / 32768


# 長編の曲の並び。始まりと締めはいつもの曲、間は「数字→なぜ→見通し」の順に替える。
# 12/29 加藤さん「長編とか全編通して同じBGMになってないか…パートとかでうまいこと分けつつ3つ以上BGM使えたら」。
LONG_FRAME, LONG_MIDDLE = "morning_tea", ("briefing", "thinking", "outlook")
SECTION_FADE = 1.4


FIRST_SONG_MIN = 12.0        # 題名の一声のすぐ後で曲を替えない


def long_sections(starts, total, closing=None):
    """章の始まりの秒から [(曲名, 始まり, 終わり)]。間の章を3つまでの続きの組に分け、組ごとに曲を替える。

    closing は締めの画面の始まり。渡せば、最後の章は間の曲のまま、締めだけがいつもの曲に戻る。
    """
    starts = sorted({0.0, *(float(x) for x in (*starts, *([closing] if closing else [])) if FIRST_SONG_MIN <= x < total)})
    ends = starts[1:] + [float(total)]
    if len(starts) < 3:
        return [(LONG_FRAME, 0.0, float(total))]
    middle = len(starts) - 2
    groups = min(middle, len(LONG_MIDDLE))
    # いちばん長く続く曲が、なるべく短くなる分け目を選ぶ
    marks = starts[1:-1] + [starts[-1]]
    cuts = min(itertools.combinations(range(1, middle), groups - 1),
               key=lambda q: max(marks[y] - marks[x] for x, y in zip((0, *q), (*q, middle))))
    names = [LONG_FRAME] + [LONG_MIDDLE[sum(i >= q for q in cuts)] for i in range(middle)] + [LONG_FRAME]
    out = []
    for name, a, b in zip(names, starts, ends):
        if out and out[-1][0] == name:
            out[-1] = (name, out[-1][1], b)
        else:
            out.append((name, a, b))
    return out


def section_track(sections, n, fade=SECTION_FADE):
    """曲をつないだ全体の長さの BGM。大きさ（LUFS）をそろえ、変わり目は前の曲が消えながら次の曲が入る。"""
    out, half = np.zeros((n, 2)), int(fade * SR / 2)
    for i, (name, a, b) in enumerate(sections):
        song = _decode(BGM_DIR / f"{name}.mp3")
        song = song * 10 ** ((-20 - loudness(samples=song)["lufs"]) / 20)
        s = max(0, int(a * SR) - (half if i else 0))
        e = min(n, int(b * SR) + (half if i < len(sections) - 1 else SR))
        part = np.stack([loop_to(song[:, c], e - s) for c in range(2)], axis=1)
        k = min(2 * half, (e - s) // 2)
        ramp = np.sin(np.linspace(0, np.pi / 2, k))[:, None]
        if i:
            part[:k] *= ramp
        if i < len(sections) - 1:
            part[-k:] *= ramp[::-1]
        out[s:e] += part
    return out


def mix_file(narration_wav, out_wav, bgm_path=None, cues=(), sections=None, **kw):
    if bgm_path and pathlib.Path(bgm_path).stem in TAPESTOP_BGM:
        kw.setdefault("ending", "tapestop")
    end = pathlib.Path(str(bgm_path)).with_name(pathlib.Path(str(bgm_path)).stem + "_end.mp3") if bgm_path else None
    if end is not None and end.exists():
        kw.setdefault("bgm_end", _decode(end))
    """読み上げの wav に BGM と効果音を重ねて out_wav（44100Hz・ステレオ）に書く。"""
    import wave
    voice = _read_wav(narration_wav)
    bgm = section_track(sections, len(voice)) if sections else _decode(bgm_path) if bgm_path else None
    y, level, gain_db = master(mix(voice, bgm=bgm, cues=cues, **kw))
    print(f"[info] 音量: {level['lufs']:.1f} LUFS を {gain_db:+.1f}dB")
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    return out_wav


def loudness(path=None, samples=None):
    """FFmpegのEBU R128実測。モノラル声も実際の再生と同じ2chで測る。"""
    import json
    import subprocess
    command = ['ffmpeg', '-hide_banner', '-nostdin', '-nostats']
    payload = None
    if samples is not None:
        x = samples if samples.ndim == 2 else np.repeat(samples[:, None], 2, axis=1)
        payload = np.asarray(x, dtype='<f4').tobytes()
        command += ['-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', 'pipe:0']
    else:
        command += ['-i', str(path)]
    command += ['-vn', '-af', 'aformat=channel_layouts=stereo,loudnorm=print_format=json', '-f', 'null', '-']
    result = subprocess.run(command, input=payload, capture_output=True, check=True)
    log = result.stderr.decode('utf-8', errors='replace')
    measured = json.loads(log[log.rfind('{'):log.rfind('}') + 1])
    return dict(lufs=float(measured['input_i']), true_peak_dbtp=float(measured['input_tp']))


# 完成の大きさ。YouTube は -14 LUFS を超えた音を下げるが、小さい音は上げない。
# 12/22 の実測：公開済みのショートも長尺も -22 前後で、YouTube の記録でも目標より 8.4dB 小さかった。
TARGET_LUFS = -15.0
MAX_BOOST_DB = 12.0
PEAK_DBTP = -2.0


def limit(samples, ceiling_db, window=.005):
    """天井を越える所だけ、前後 5 ミリ秒でなめらかに下げる。左右は同じ量だけ下げる。"""
    ceiling = 10 ** (ceiling_db / 20)
    peak = np.max(np.abs(samples), axis=1)
    if not len(peak) or peak.max() <= ceiling:
        return samples
    need = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    half = max(1, int(window * SR))
    # 前後 half の最小値 → 同じ幅の平均。平均しても、必要な量より浅くならない。
    low = np.pad(need, 2 * half, constant_values=1.0)
    width, span = 1, 2 * half + 1
    while width < span:
        step = min(width, span - width)
        low = np.minimum(low[:-step], low[step:])
        width += step
    total = np.cumsum(np.concatenate([[0.0], low]))
    smooth = (total[span:] - total[:-span]) / span
    return samples * smooth[:, None]


def master(samples):
    """完成の音を TARGET_LUFS へそろえる。(音, 前の大きさ, 上げ下げの dB) を返す。"""
    import math
    level = loudness(samples=samples)
    if not math.isfinite(level['lufs']):
        return samples, level, 0.0
    gain_db = min(MAX_BOOST_DB, TARGET_LUFS - level['lufs'])
    out = limit(samples * 10 ** (gain_db / 20), PEAK_DBTP - .5)
    # 標本の間の山（真のピーク）が残った分は、全体を下げて収める。
    over = loudness(samples=out)['true_peak_dbtp'] - PEAK_DBTP
    if over > 0:
        out = out * 10 ** (-over / 20)
        gain_db -= over
    return out, level, gain_db


def _write_pcm(path, samples):
    import wave
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(2)
        stream.setsampwidth(2)
        stream.setframerate(SR)
        stream.writeframes((np.clip(samples, -1, 1) * 32767).astype('<i2').tobytes())


def mix_short_file(narration_wav, out_wav, bgm_path, cues=()):
    """ショートは声より15 LU小さいBGM。長編のmix_fileの設定は保つ。"""
    import json
    import math
    out_wav = pathlib.Path(out_wav)
    if not pathlib.Path(bgm_path).is_file():
        raise ValueError(f'ショートのBGMがありません: {bgm_path}')
    voice = _read_wav(narration_wav)
    n = len(voice)
    v = np.repeat(voice[:, None], 2, axis=1)
    voice_level = loudness(samples=v)
    if not math.isfinite(voice_level['lufs']):
        raise ValueError('読み上げが無音です')
    original = _decode(bgm_path)
    b = np.stack([loop_to(original[:, c], n) for c in range(2)], axis=1)
    b *= duck_gain(voice, -3)[:, None]
    # 既存のペダルの余韻を保ち、動画の最後で曲を終える。
    ending = pathlib.Path(bgm_path).with_name(pathlib.Path(bgm_path).stem + '_end.mp3')
    if ending.is_file():
        tail = _decode(ending)[:n // 2]
        start = n - len(tail)
        k = min(start, int(.8 * SR))
        if k:
            b[start-k:start] *= np.linspace(1, 0, k)[:, None]
        b[start:] = tail * duck_gain(voice, -3)[start:, None]
    elif pathlib.Path(bgm_path).stem in TAPESTOP_BGM:
        k = min(n // 2, int(.9 * SR))
        if k:
            b[-k:] = tape_stop(b[-k:])
    else:
        k = min(n // 2, int(.45 * SR))
        if k:
            b[-k:] *= np.linspace(1, 0, k)[:, None]
    music_level = loudness(samples=b)
    if not math.isfinite(music_level['lufs']):
        raise ValueError('BGMが無音です')
    b *= 10 ** ((voice_level['lufs'] - 15 - music_level['lufs']) / 20)
    effect = np.zeros(n)
    cues = list(cues)
    for at, kind, variant, db in cues:
        if 0 <= at < n / SR:
            sample = sfx.make(kind, variant)
            sample = sample / (np.max(np.abs(sample)) + 1e-9)
            sfx.place(effect, sample, at, 10 ** (min(0, db) / 20))
    # 効果音のピークは声のピークより12dB以上下。重なっても上限を越えない。
    if np.max(np.abs(effect)) > 0:
        effect *= min(1.0, np.max(np.abs(voice)) * 10 ** (-12 / 20) / np.max(np.abs(effect)))
    fx = np.repeat(effect[:, None], 2, axis=1)
    mixed = v + b + fx
    mixed, _, gain_db = master(mixed)
    gain = 10 ** (gain_db / 20)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    _write_pcm(out_wav, mixed)
    final = loudness(path=out_wav)
    report = dict(policy='short-20261108', bgm=str(pathlib.Path(bgm_path).name),
        voice=voice_level, music_before_gain=music_level,
        bgm_below_voice_lu=15.0, gain_db=gain_db,
        bgm_measured=loudness(samples=b * gain), voice_measured=loudness(samples=v * gain),
        sfx_peak_dbfs=20 * math.log10(max(1e-9, float(np.max(np.abs(fx * gain))))),
        cues=[list(cue) for cue in cues], mixed=final)
    difference = report['voice_measured']['lufs'] - report['bgm_measured']['lufs']
    report['bgm_below_voice_lu'] = round(difference, 2)
    report['pass'] = 13 <= difference <= 17 and final['true_peak_dbtp'] <= -1.5 and final['lufs'] <= -13
    out_wav.with_name('audio_mix.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if not report['pass']:
        raise ValueError(f'ショートの音量検査が不合格: {report}')
    return out_wav


def verify_short_video(path):
    """圧縮後の音にも検査をかける。記録がない長編はこの処理を呼ばない。"""
    import json
    video = pathlib.Path(path)
    report_path = video.parent / 'audio_mix.json'
    if not report_path.exists():
        raise ValueError('ショートの混音記録がありません')
    report = json.loads(report_path.read_text(encoding='utf-8'))
    report['encoded'] = loudness(path=video)
    report['encoded_pass'] = (report['encoded']['true_peak_dbtp'] <= -1.0
                              and report['encoded']['lufs'] <= -12)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    video.with_suffix('.audio_mix.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if not report['encoded_pass']:
        raise ValueError('完成ショートのラウドネス・真のピークが上限を越えました')
    return report['encoded']
