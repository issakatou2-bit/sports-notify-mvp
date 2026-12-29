# 打球の計算と受け渡し

## 再現

リポジトリの直下で実行する。計算部分は Python 標準機能のみ。

```sh
python scripts/ball_flight.py
python scripts/ball_flight.py --out build/wind_demo --kmh 169 --angle-deg 28 --spray-deg 15 --back-rpm 2200 --side-rpm 700 --wind-x 2 --wind-y -3 --temp-c 21 --humidity-pct 50 --sea-pressure-hpa 1013.25
python scripts/test_ball_flight.py
```

既定の出力先は build/ball_flight。海抜0mとクアーズの標高を同時に書く。
任意の標高なら Python から `fly(Hit(), Air(elevation_m=500))` を呼ぶ。
本塁を原点に x は右翼側、y は中堅、z は上。方向角は中堅から右翼へ正。風は吹いていく向きの成分（m/s）。正の横回転は中堅に打った球を左へ曲げる。
trajectory.json の tracks.sea と tracks.coors に air、rho（kg/m³）、points（[秒,x,y,z]）、d（原点から着地までの水平距離）、t（滞空秒）、top（標本中の最高点）が入る。距離は m。1/60秒刻みで最後は地面との交点までの端数。
path.json は同じ2条件を sea/coors の p（[水平距離,高さ]、mm丸め）と d,t,top にしたもの。曲がりは消える。実時間・横変位が必要な場合は前者を使う。

## 出典と選択

- [A. M. Nathan, Analysis of Baseball Trajectories, 2017](https://baseball.physics.illinois.edu/TrajectoryAnalysis.pdf) の式1～10。重力と空気に対する速度から抗力・揚力を合成。2016年のトロピカーナ・フィールドでの解析。係数の推定に使った範囲は初速90 mph以上、仰角20～35°。速度依存を無視する根拠は60～110 mph。範囲外にも数式は適用できるが精度は未確認。
- [Nathan 3D計算表の説明](https://baseball.physics.illinois.edu/trajectory-calculator-new3D.html) と [2026年6月版](https://baseball.physics.illinois.edu/TrajectoryCalculator-new-3D-June2026.xlsx) の BattedBallTrajectory-1 を採用。論文の無回転項0.297と表の0.3008は異なる。照合先に合わせて表の G2:G3, G6:G8 を使う。論文に従い回転減衰なし。表の tau=10000秒に近い。表の flag=0 と同様に回転の大きさを一定とする。回転軸は初速に垂直で空間に固定。ジャイロ回転・縫い目・突風・打球ごとの球の違いは含めない。
- [MLB球場情報](https://statsapi.mlb.com/api/v1/venues/19?hydrate=fieldInfo,location) の location.elevation は5190 ft（1581.912 m）。[球団の寸法表](https://www.mlb.com/rockies/ballpark/ground-rules) をフェンスの基準とする。軌道は平らな地面まで。壁や座席との衝突を計算しない。

## 式

気温 T（℃）、相対湿度 H（%）、海面更正気圧 P（hPa）、標高 h（m）。現地の気圧を P に入れると標高の効果が二重になる。表の D2,D5,D20,D21 を換算した近似で、標準大気の全高度に適用する物ではない。

```text
p = P × 760/1013.25 × exp(−0.0001217 h)             [mmHg]
e = H/100 × 4.5841 × exp((18.687−T/234.5) T/(257.14+T))
ρ = 1.2929 × 273/(T+273) × (p−0.3783 e)/760       [kg/m³]
u = 球速ベクトル − 風速ベクトル
n = hypot(逆回転, 横回転)                           [rpm]
S = R × 2π n/(60 |u|)
Cd = 0.3008 + 0.0292 n/1000
Cl = 1.12 S/(0.583 + 2.333 S)
a = (0,0,−9.80665) + ρπR²|u|/(2m) × (−Cd u + Cl (回転軸の単位ベクトル × u))
```

球の質量 m は5.125 oz、半径 R は周長9.125 inから換算（表 B1:B2）。無回転なら揚力0、相対速度0なら空気力0。位置と速度を4次ルンゲ・クッタ法で同時に進め、着地だけ直前と直後を線形補間。

## 公開表との照合

両例とも表の初期値そのまま。100 mph、30°、中堅、逆回転2837 rpm、本塁から前方2 ft・高さ6 ft、海抜0 m、75°F、湿度50%、29.92 inHg、無風。表の B29 と B27 に保存された結果に対する「こちらの値 − 表の値」。

|シート|横回転 rpm|表の距離 ft|今回 ft|差 m|表の秒|今回の秒|
|---|---:|---:|---:|---:|---:|---:|
|BattedBallTrajectory-2|0|407.251|408.420|+0.356|5.7127|5.7164|
|BattedBallTrajectory-1|849|402.327|403.473|+0.349|5.6230|5.6268|

後者の左右位置は表 −39.852 ft、今回 −39.759 ft。表は mph を1.467倍して ft/s にし、0.01秒ごとに直前の加速度で進める。今回はSI単位に換算し積分方法も異なる。各差の寄与は切り分けていない。退行試験の許容は距離0.5 m、時刻0.02秒、左右0.1 m。公開表との一致を守る値で、実打球の予測精度は別に測る。

## 実測との差（2026-12-30）

Baseball Savant の 2024〜2026年レギュラーシーズン、速さ96〜101mph・角度25〜31度の7,104本（クアーズ256本）では、クアーズの伸びは +5.4m（95%の幅 4.9〜5.9）。同じ条件の計算は +6.8m（標高150mの球場との差）で、回転・横回転・気温・角度・抗力・揚力を1つずつ動かしても +5.9〜7.6m。理由は未確定。**画面に出す伸びは実測の値を使い、計算は軌道の形に使う。**
