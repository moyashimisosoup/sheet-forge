# APP-037 Sheet Forge — Claude Code 全体監査引継ぎ
HANDOFF_READY / 2026-12-26 09:26 JST（会話時刻）
当時の引継ぎの記録。リポジトリは2026-12-29から公開を前提にしている。
## 正本と基準
https://github.com/moyashimisosoup/sheet-forge
APP-037、App Factory Issue #27、work_id未照合（重複採番禁止）。
開発 branch feature/m1-m2-synthetic-core、監査基準 HEAD 9d35ccb057d6286363ffe74006186bdb81576dc3、main/base de56e50b9cd7b8899b3725b44374e4fd14a540a0。PR #1 open/draft/未統合。v0.1.12 evaluation。CI https://github.com/moyashimisosoup/sheet-forge/actions/runs/48229932318 全3ジョブ成功。2026-12-26にPR・version・CI再照合済み。本書追加コミットは文書のみ。実機最終検収、正式署名、実認証更新、main統合は未確認/未実施。
## 自律的なローカル環境構築
既存の専用clone/worktreeを探す（限定した開発用ルートのみ、個人/学校データを探索しない）。存在すれば git status、remote、branch、HEAD、未コミット差分を確認し保全。なければユーザー権限の書込可能な開発用ルートに sheet-forge-audit 等の未使用フォルダを自分で作り、認証済み gh/git で Private repo をcloneする。固定絶対パスを前提としない。認証不可なら停止して本人へ必要操作を報告。資格情報を表示・保存しない。
git fetch origin; git status; gh pr view 1; gh run list で最新状態を照合し、既存成果を優先。最新開発HEADから監査専用branch/worktree（例 audit/20261226-sheet-forge、既存名衝突時は別名）を作る。既存作業を上書きしない。AGENTS.md、docs/SECURITY.md、docs/WINDOWS_ACCEPTANCE.md、docs/DISTRIBUTION_V2.md、docs/ROADMAP.md、App Factory共通技術資産カタログ・関連Issue・Windows配布規約を読む。依存は既存の固定要件に従い専用venvへ。実データと分離した合成fixture・出力・ログ用フォルダを自分で用意する。
## 製品目的
Excel匿名化に留まらず、開発用の架空帳票と構造JSONを端末内で生成する。項目名、型、表配置、複数表/シート、結合見出し、書式近似、ID連動、数値/日付範囲、合成SUM、限定承認式保持、構造JSONからの再生成。元値・元式本文はJSONに含めない。旧v2は不足書式を既定値にする。入力→分析→出力の3段階を維持。
## 監査と改善の範囲
1. 安全性最優先。元ファイル非変更、通信遮断、隠しシート/セル、コメント、外部リンク、名前定義、埋込、メタデータ、ZIP爆弾、式注入、漏洩、衝突検査、出力失敗時停止を独立合成fixtureで再検証。合否判定等の明示語による全モード停止と過不足を評価。元式の限定文法、参照先、定数漏洩、保持承認、JSONの重複キー・未知項目・上限・型・整合性・式/実値非復元を重点監査。JSONの見出し/シート名等も機密になり得る。
2. 機能・精度。多段見出し、複数表、型推定、空欄、日付、数値ID、主外キー、行数変更、書式、生成規則、旧JSON互換とroundtrip、元Excelなしの再生成。未対応を黙って成功扱いしない。
3. UI/UX。Windowsの通常操作、DPI 100/125/150/200%、小画面、ダイアログ切れ、キーボード/マウス、フォーカス、戻る/やり直し、エラーの具体性、処理中の応答性、保存先、設定永続化、更新入口を実機で点検。操作回数を減らし日本語を自然に。過剰警告を避ける。保存時注意は「AI活用のための利用時には、注意してお使いください。」を基本に、通常例（一般的なアンケート・名簿・個人のデータ処理で使っている数式等）と注意例（社外秘の項目名、独自の原価計算等、組織レベルの秘密にかかわる数式等）を吹き出し等で対比。通常例も無条件安全とはしない。注意の非表示設定は強制停止や検査を迂回しない。
4. Windows配布。KOMU DESKに近い更新体験、自己展開Setup EXE、ユーザー単位導入、安定ランチャー、更新確認、旧版復帰、削除、破損拒否、署名pin、版番号、チェックサム、依存/ライセンス、SmartScreenを点検。v0.1.12 TRUSTED_SIGNER_SHA256 は空。署名必須ゲートを解除しない。更新は既定OFF、明示同意、固定Private repo、元ファイルを閉じた状態のみ。ログイン不要の直接EXE提供は過去に実施したが恒久匿名配布とは別。公開/契約/購入/証明書信頼設定/正式署名は別承認。App Factory共通基盤との重複を評価。
5. 保守性・テスト。studio.py、schema_import.py、gui.py、privacy.py、formula.py、generators.py、evaluation_feed.py、installer、CIを中心に、責務、例外、境界、回帰、依存、パッケージを監査。既存テストを先に実行し、修正前後の再現証拠を残す。危険な変更は分離し、裁定不要の修正は小さなコミットで進める。実機試験は独立合成データのみ。
## 証拠と成果物
過去Setup artifact 16248758007（期限2027-01-08 13:40 JST、現在の存在は再確認要）。当時ZIP SHA256 05eeafc26f9b22f4159c4a78ed57ecd36273b7b66f148e13e9acc2aad06b891b、EXE SHA256 8bbf6bad6b727348dd7a4235ba50141e468b2b9f95f66ffa6fe4c793edbcb107。未署名評価版。過去の直接リンクの有効性を仮定しない。
監査結果はPrivate repoの docs/audit/ 等へ、基準HEAD・環境・再現手順・重大度・修正・テスト結果・残課題を記録。監査専用branchをpushしPRで共有。既存PRとの競合を明示し、main merge/公開は別承認。実機導入・更新は本人端末の変更を伴う場合に承認確認。公開台帳へPrivate URL/詳細を書かない。実データ、実ファイル名/パス、資格情報、実データ由来ログをGitHub/AI/CIに送らない。実データ利用は安全性受入後。
最終報告はコード、CI、EXE、実機、配布を区別し、branch/HEAD/PR/CI/成果物ハッシュ、未確認、戻し方、次の1操作を提示。work_idは既存登録を照合。次の1操作は専用clone/worktreeの準備と最新HEAD照合。
