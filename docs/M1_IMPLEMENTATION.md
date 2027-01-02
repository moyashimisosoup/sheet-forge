# M1/M2 最小実装
Python + openpyxlを暫定採用（MIT、https://pypi.org/project/openpyxl/）。defusedxmlでXML事前検査、openpyxlのlxml経路を明示無効化。公式 https://openpyxl.readthedocs.io/en/stable/ のXML安全注意を参照。依存は固定、配布前に全依存ライセンス・脆弱性とロック/ハッシュを確認。 .NET/Open XML SDK比較とGUI技術選択は未完。標準ライブラリのCLIを先行。
対象: xlsx/各可視シートの1行目見出し、単一表。隠しシート/行/列は除外、型推定と安全な表示形式の部分集合、一般化したシート/列名、新規ワークブック生成、手動規則API、構造JSON。元のZIP部品や値をコピーしない。生成結果は候補、実データ利用禁止。
未完: 多段/複数領域、結合/幅/色/元見出しの個別承認、IDパターンと参照キー制約、入力規則、出力再読込の本番ゲート、元値一致・全パーツ意味的監査、制限の敵対的検証、通信遮断、GUI、Windows配布。生成データの偶然一致や構造由来の漏えいは保証しない。
合成 fixture のみで python -m unittest discover -s tests -v。依存導入は処理前の開発環境のみ。CI/実機結果は別途記録。
