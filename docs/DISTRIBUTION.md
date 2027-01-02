# APP-037 Windows 配布・更新基盤 v0.1.0

初期の設計の記録。いまの配布と更新は [DISTRIBUTION_V2.md](DISTRIBUTION_V2.md) の最新の節に従う。

2026-12-08 / 評価版。App Factory Windows Kit提案とKOMU DESK PR #39の契約を参照して個別実装。共通キットは未完成。
- 日本語/英語 Inno Setup、HKCU、管理者権限不要、LocalAppData/Programs配下の専用空フォルダのみ選択可。既存登録先への上位版のみ許可。同版再導入と旧版上書きは評価版では拒否。Start Menu、任意Desktop、任意自動起動（既定OFF）。
- 版別 versions/<version>/ に配置。更新時は旧版を上書きせず保持。Setupがショートカット/登録を更新。前版へのactive pointer自動復帰/正常起動後切替は未実装。旧版は更新時に残るが、標準アンインストールでは管理対象の実行ファイルを削除。Excel、設定、ローカル更新フォルダは削除しない。
- 更新メニュー: ローカルの更新フォルダを開き、認可済み経路から取得した SheetForge-Setup-X.Y.Z.exe を配置。任意の起動時/待機時自動候補検出は既定OFF、通知のみ。明示確認→別スレッドで検証→正常終了→再検証→Setup起動。Excelロード中は更新不可。Private GitHubの無認証取得・PAT埋込・オンラインfeedなし。Windows Authenticode Valid + 固定SHA256証明書pin + ProductName + 数値版を必須とする。pin未設定は適用停止。独立署名manifest、失効・鍵更新、真正な署名済みA→Bテストは後続。
- 署名済みインストーラーの作成・ライセンス審査・配布元設定は共通署名担当と別承認。未署名評価版の自動適用は禁止。検証時のOS失効照会はあり得る。ローカル検出に通信なし。TOCTOU/同一ユーザー攻撃、全実行ファイル署名、ファイル所有マニフェスト、安定launcher/ロールバック、実機・非管理者検証は未完。
- CIでは合成ファイル、Setupの直接実行で初回・異なる版への更新・旧版ファイル保持・パス/リンク拒否・削除時データ保全を検査する。署名ゲートを回避した自動更新テストではない。GitHubのPrivate artifact限定。正式公開なし。
