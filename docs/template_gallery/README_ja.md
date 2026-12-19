# 標準テンプレート作図例

[English](README.md) · [日本語](README_ja.md)

全27種類をグラフエディタで描画しました。すべて数式で作った合成データです。画像を選ぶと拡大できます。

[テンプレートの使い方](../graph_viewer_manual.md#標準テンプレート) · [作図スクリプト](render.py)

既定の **Journal Classic** を使用しています。XRD条件マップは強度をViridisで表示します。

## 汎用

| 作図例 | 入力と見どころ |
|---|---|
| [![XY plot](xy.png)](xy.png) | **XY plot**<br>時間と信号に、各点の誤差を追加。 |
| [![Line comparison](lines.png)](lines.png) | **Line comparison**<br>同じ時間軸で減衰速度の異なる2系列を比較。 |
| [![Scatter plot](scatter.png)](scatter.png) | **Scatter plot**<br>2系列を丸と四角で区別。 |
| [![Stick spectrum](sticks.png)](sticks.png) | **Stick spectrum**<br>ピーク位置と強度をゼロ基準の棒で表示。 |

## 粉末回折

| 作図例 | 入力と見どころ |
|---|---|
| [![XRD stacked scans](xrd_stack.png)](xrd_stack.png) | **XRD stacked scans**<br>ピーク位置が少しずつずれる3本のスキャンを縦積み。 |
| [![XRD · Parent structure comparison](xrd_parent.png)](xrd_parent.png) | **XRD · Parent structure comparison**<br>3本のスキャンと、母構造に見立てた参照ピーク表を下段で比較。 |
| [![XRD condition map](xrd_map.png)](xrd_map.png) | **XRD condition map**<br>回折角・温度・強度の3列からピークの移動を可視化。 |
| [![XRD Rietveld display](xrd_rietveld.png)](xrd_rietveld.png) | **XRD Rietveld display**<br>観測・計算プロファイルと反射位置を入力し、下段に差を表示。精密化は行いません。 |

## 磁性

| 作図例 | 入力と見どころ |
|---|---|
| [![MPMS ZFC / FC molar susceptibility](mpms_zfc_fc.png)](mpms_zfc_fc.png) | **MPMS ZFC / FC molar susceptibility**<br>温度・磁場・磁気モーメントと質量情報からZFCとFCのモル磁化率を比較。 |
| [![MPMS · Curie–Weiss](inverse_chi.png)](inverse_chi.png) | **MPMS · Curie–Weiss**<br>補正した磁化率の逆数と入力したCurie–Weiss直線。 |
| [![MPMS · M–H](mh.png)](mh.png) | **MPMS · M–H**<br>磁場の往復掃引。挿入図で低磁場のヒステリシスを拡大。 |

## 熱容量

| 作図例 | 入力と見どころ |
|---|---|
| [![PPMS · Cp–T](cp_t.png)](cp_t.png) | **PPMS · Cp–T**<br>温度に対するモル熱容量を2系列で比較。 |
| [![PPMS Cp/T versus T²](ppms_cp.png)](ppms_cp.png) | **PPMS Cp/T versus T²**<br>温度・熱容量・誤差と質量情報からCp/Tを計算し、入力したモデルと比較。 |

## 電気輸送

| 作図例 | 入力と見どころ |
|---|---|
| [![PPMS · ρ–T](rho_t.png)](rho_t.png) | **PPMS · ρ–T**<br>温度と抵抗率を使い、2系列の交差を比較。 |
| [![Magnetoresistance](mr.png)](mr.png) | **Magnetoresistance**<br>ゼロ磁場の抵抗を基準に磁気抵抗を表示。 |
| [![Hall · ±H](hall.png)](hall.png) | **Hall · ±H**<br>正負の磁場に対応する2系列から反対称成分を抽出。 |
| [![Arrhenius](arrhenius.png)](arrhenius.png) | **Arrhenius**<br>抵抗率の自然対数を1000/Tに対して表示。 |
| [![3D Mott VRH](vrh.png)](vrh.png) | **3D Mott VRH**<br>同じ対数表示で温度の−1/4乗を横軸に使用。 |
| [![Carrier density](carrier.png)](carrier.png) | **Carrier density**<br>キャリア密度が数桁変化する例。縦軸は対数。 |
| [![Carrier mobility](mobility.png)](mobility.png) | **Carrier mobility**<br>温度上昇に伴う移動度の低下。 |

## 電子・格子振動

| 作図例 | 入力と見どころ |
|---|---|
| [![Bands + DOS](bands.png)](bands.png) | **Bands + DOS**<br>経路上のバンドと状態密度を共通のエネルギー軸で比較。 |
| [![Phonon dispersion](phonon.png)](phonon.png) | **Phonon dispersion**<br>経路座標に沿って2本の振動分枝を比較。 |

## 電気化学・分光・光学

| 作図例 | 入力と見どころ |
|---|---|
| [![Nyquist](nyquist.png)](nyquist.png) | **Nyquist**<br>インピーダンスの実部と虚部から等縮尺で半円を表示。 |
| [![Raman](raman.png)](raman.png) | **Raman**<br>ラマンシフトに対する2系列を縦にずらして表示。 |
| [![XPS](xps.png)](xps.png) | **XPS**<br>結合エネルギーの降順で観測値・モデル・背景・成分を重ね、残差を下段に表示。 |
| [![Tauc · direct](tauc.png)](tauc.png) | **Tauc · direct**<br>光子エネルギーと吸収係数から直接遷移の二乗表示を作成。 |
| [![Tauc · indirect](tauc_indirect.png)](tauc_indirect.png) | **Tauc · indirect**<br>間接遷移の例。縦軸は積の平方根。 |
