# Sheet Forge

Excelメタデータ取得・架空データ作成機。元データをAIや外部サービスへ提供せず、構造を保った合成テスト用ワークブックと構造仕様を生成するローカルファーストの開発支援ツール。

状態: M0 初期設計・初期化完了。実装・CI・配布・実機検証は未実施。APP-ID: APP-037（Session Deck台帳登録・読戻し済み）。
- [初期設計](docs/DESIGN.md)
- [安全要件・検収](docs/SECURITY.md)
- [開発ロードマップ](docs/ROADMAP.md)
- [作業規約](AGENTS.md)
- 作成根拠: App Factory Issue #27 / Actions #47933614303（2026-12-08 JST）

対象はまず Windows の完全オフライン利用、xlsx。元ファイルを読み取り専用とし、出力は新規生成。実データ、実物帳票、対応表をGitHubやAIに渡さない。実行可能なアプリはまだ存在しない。

台帳: [Session Deck APP_PORTFOLIO](https://github.com/moyashimisosoup/session-deck/blob/main/docs/APP_PORTFOLIO.md)（公開可能な概要のみ）。登録コミット: ac853bfe9d0cc874e445f404b7ca166c8a863416。
