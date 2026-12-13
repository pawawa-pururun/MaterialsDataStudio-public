# 参照データベースの導入・ライセンス

[English](reference_databases.md) | [文書一覧](index.md)

DBは任意導入で、MDSの更新後も保持します。Setupに大容量DBは含みません。
**XRD → Open Phase Search–Match → Reference Databases…** を開きます。
既定の **COD + MP + User CIF** は導入済みの各参照をまとめて検索します。

## COD Inorganic

`COD-Inorganic-2026-07.zip` を取得し、**Install / Import ZIP…** で読み込みます。
4つの対応DBを検証して登録します。登録解除によって元のダウンロードZIPは削除しません。

出典：Cuocci, Corrado; Moliterni, Anna; Altomare, Angela,
*QualX reference databases from the Crystallography Open Database (COD) for powder diffraction phase identification*。
version 2026-07、COD snapshot 2026-07-02。
[DOI 10.5281/zenodo.23297507](https://zenodo.org/records/23297507)。
加工済みQualX参照DBは **CC BY 4.0**、元のCODはCC0です。
MDS配布版ではDB本体を変更せず、日英の告知を追加しています。
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。

共有時は帰属表示・licenseリンクを保持してください。参考文献：
[QualX / Altomareほか2015](https://doi.org/10.1107/S1600576715002319)、
[COD / Gražulisほか2009](https://doi.org/10.1107/S0021889809016690)、
[Vaitkusほか2021](https://doi.org/10.1107/S1600576721000418)。
MDSは独立したreaderを使用し、QualXプログラムを同梱しません。
MDS Match ScoreはQualX FOMや相の存在確率ではありません。

## Materials Project

**MDSのReleasesで配布する参照データベースはCOD Inorganicのみです。**
Materials Project（MP）のデータベースや索引ZIPは配布していません。
適法に入手した互換ローカル索引がある場合は、分割ファイルを同じ場所に置き、
**Import MP Index…** でいずれかを選択してください。登録前にマニフェストと
データの整合性を確認します。出典の表示と [Materials Project利用規約](https://materialsproject.org/about/terms) に従ってください。

## User CIFと共有

利用・共有の権限があるデータのみを使用してください。MDSのMITは、第三者CIF、ICSD/ICDD/PDFデータベース、研究セッションの権利を付与しません。
出力した参照にも、必要な出典・ライセンス・変更表示を保持してください。
