# Sheet Forge

Excelメタデータ取得・架空データ作成機。元データをAIや外部サービスへ提供せず、構造を保った合成テスト用ワークブックと構造仕様を生成するローカルファーストの開発支援ツール。

状態: v0.1.5 実用検収候補。v0.1.4 CI全成功（47964412282）。v0.1.5は最新CIで検証。正式署名・Windows物理検収・機密実データ利用は別判定。APP-ID: APP-037（Session Deck台帳登録・読戻し済み）。
- [初期設計](docs/DESIGN.md)
- [安全要件・検収](docs/SECURITY.md)
- [実機検収](docs/WINDOWS_ACCEPTANCE.md)
- [評価版仕様](docs/M2_M6_EVALUATION.md)
- [開発ロードマップ](docs/ROADMAP.md)
- [作業規約](AGENTS.md)
- 作成根拠: App Factory Issue #27 / Actions #47933614303（2026-12-08 JST）

対象はまず Windows の完全オフライン利用、xlsx。元ファイルを読み取り専用とし、出力は新規生成。実データ、実物帳票、対応表をGitHubやAIに渡さない。実行可能な評価版あり。合成データ専用。更新通信は利用者の明示同意でExcel未ロード時に限定。

台帳: [Session Deck APP_PORTFOLIO](https://github.com/moyashimisosoup/session-deck/blob/main/docs/APP_PORTFOLIO.md)（公開可能な概要のみ）。登録コミット: ac853bfe9d0cc874e445f404b7ca166c8a863416。

## 使い方
Private Actionsの検収済みSetupを取得し、架空Excelで確認する。Excelを開く→表範囲/見出し行数を確認（複数表・候補提案）→生成型/詳細規則→プレビュー→出力全体の人手確認→別名保存。見出し・元値は既定で保持しない。承認した範囲だけ例外。評価用Setupには独立生成の検収用xlsxを同梱。元Excelや出力をAIに送る前に内容を確認する。

v0.1.6 UI: 項目名を残すことを標準選択し、生成前に非機密であることを確認する。入力→分析→出力。ダミーExcelが主出力、JSONは補助。元値の保持は個別承認のみ。

v0.1.7: 標準／機密構造保護／カスタムの3モード。元データや構造の機密性は別々に確認する。注意事項は端末内で定型検査し、出力には含めない。

v0.1.8: 評価版更新確認とPrivate Actions配布ページへの入口。未署名版の自動適用は不可。正式署名済みRelease更新は信頼設定後に使用。
