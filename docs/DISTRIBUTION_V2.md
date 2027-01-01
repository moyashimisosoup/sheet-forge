# 配布・更新 v0.1.1
v0.1.0のSetup lifecycle CI 47946288931 全ジョブ成功。今回: stable launcher、pending/active/previous registry、合成起動試験後active切替、起動直後終了時に前版へ復帰（タイムアウトで生存中のプロセスは強制終了しない）、固定Private repoの評価版release確認・取得、GitHub CLI既存認証、サイズ・SHA256・署名pin・製品・版を検査。オンライン自動確認は既定OFF、明示同意後、Excel未ロード時だけ。自動適用ではなく利用者確認後にSetup起動。GH CLIはProgram Filesへの別途導入・認証が必要。PATをアプリが読まない。公開feedなし。
署名pinは空欄でfail closed。未署名評価版は手動Setupのみ。署名済みPrivate prereleaseの作成、実認証接続、署名済みA→B適用、実機、実ネットワーク隔離、独立署名manifest、同一ユーザーによる改ざん対策は未検収。CIでSetup直接導入・更新・旧版保持・失敗候補拒否・削除保護を検証する。正式署名/公開/権限変更は別工程。実データ利用不可。

追加: --repairは合成起動試験で旧版を確認して復帰、高水位版番号は保持。CI専用の一時自己署名鍵によるAuthenticode実検査・破損拒否を追加。CI用鍵は製品に埋め込まない。署名済みSetupの直接導入とアプリ内署名検証は別の検査であり、実際のPrivateオンライン更新全経路の検収とは区別する。

署名済みPrivate draft用のworkflow_dispatchを追加。main + sheet-forge-signing environment、pin一致・PFX adapter・timestamp必須、app/launcher/Setup/uninstaller署名、checksum、Private draft限定。実際のApp Factory署名providerがPFX非対応ならadapterを交換。保護environment/証明書/pin/秘密値は未設定、実行していない。CIの一時自己署名鍵は製品に混入させない。

2026-12-08 09:23 JST: CI 47952976004 confirmed authentic test signer pin and numeric 0.1.2 match; Inno Setup pads ProductName with ASCII spaces. Normalize only trailing ASCII space before exact product match; reject leading/other whitespace and other names. Actual signed production release remains disabled.

## 最終配布ゲート（v0.1.4後）
App Factory main 2482399d6a0a524c89750f67cf34f7531ff8ffeb の評価キット・adapter契約・受入条件を照合。既存のApp ID/Setup契約、Private gh CLI経路と旧版復帰を維持する。共通ソースは未転載（権利と実アプリ移行は別承認）。実用署名にはWindows Authenticode Valid、固定証明書SHA256、製品/数値版、タイムスタンプ証明書の存在を要求する。後者は完全なtimestamp policyではない。CI専用の一時鍵は製品のstage/launchでは拒否し、CIだけ内部関数で真正性/破損拒否を別検査。版成分は0〜99に制限してinstaller rankと一致。署名workflowは明示dispatch、本人確認済み正確なmain SHA・非機密検収参照、Private確認、同じSHAのmain push CI全3ジョブとWindows通信遮断・Setup lifecycle成功、pin、保護environmentを要求。参照の入力は実地検収を自動的に証明しない。PFX adapterはprovider選択/権利/保護environmentの承認後のみ。秘密値・証明書をこのチャットに送らない。

## v0.1.8 評価版の更新入口
Releasesが空でpin未設定の間も、入力画面・更新メニューから最新版を確認できるようにする。既存のGitHub CLI認証で固定Private repo/test.ymlの直近3成功runを調べ、同一repoのmain pushまたは承認された開発ブランチPR、成功状態、artifact名/版/期限/サイズ/digest/run紐付を検査。評価版はブラウザーでartifactを取得し、利用者が別途Setupを実行する。未署名自動適用、署名ゲート緩和、トークン取得は行わない。CLI未導入/認証失敗時は固定Actionsページへの明示確認付き入口。自動確認は既定OFF・Excel未ロード時のみ。実際のPrivate認証接続は実機検収。正式署名済みReleasesが使用可能な場合は既存の署名付きstageを優先する。


## v0.1.10 評価版取得
KOMU DESKの評価版は固定Public Releaseとdigest、明示承認、旧版保持で運用するが、Sheet ForgeはPrivateかつ署名必須の適用規約を維持する。既存gh認証でActions artifactを明示取得し、サイズ上限、外側GitHub SHA256、ZIPの固定4ファイル、Setupの内側SHA256を検証。新規ローカルフォルダーにSetupのみ取り出す。未署名の実行は利用者の手動操作のみ。署名付き更新の自動取得・適用経路は従来どおり。署名pin未設定、正式な自動適用と実認証ダウンロードは未検収。

## v0.1.13
版番号は sheet_forge/version.py から導き、CIとインストーラーへの直書きをやめた。依存はハッシュ、Actionsはコミットで固定。アイコンと THIRD_PARTY_NOTICES.txt を同梱。更新確認は、開発ブランチのPRとmainのpushを別々に直近2件ずつ調べる。多重起動時は、同じ導入先から起動した窓を前に出す。同版の再導入は従来どおり拒否し、変更は裁定待ち。署名pinは空のまま。

## v0.1.14
同じ版のSetupの再実行を、修復として許可する（利用者の裁定 2026-12-26）。登録済みの導入先だけが対象で、リンクの検査と起動検査は通常の更新と同じ。PreviousVersionは変えない。旧版の上書きは拒否。アプリ内の更新は、従来どおり新しい版だけを受け付ける。CIでは、本体を壊してから同版を入れ直し、ハッシュと登録が元に戻ることを確認する。

## v0.1.15
導入と更新の動作は0.1.14と同じ。貼り付けの読み取りだけを直した。

## v0.1.16
導入直後の起動確認の制限を45秒から150秒、通常の起動を待つ時間を20秒から60秒にした。Tclのタイムゾーンのファイル（609個）は使わないため、ビルド後に `tools/build_files.py trim` で除く。導入、更新、旧版復帰の手順は変えていない。

## v0.1.17
GitHub CLIに複数のログインがあっても、更新の確認と取得では配布元アカウント（moyashimisosoup）を使う。上の「PATをアプリが読まない」「トークン取得は行わない」は、この一時的な受け渡しに限って例外とする。導入、更新、旧版復帰の手順は変えていない。

## v0.1.18
導入と更新の動作は0.1.17と同じ。列の種類の判定と、番号の桁数だけを直した。

## v0.1.19
導入と更新の動作は0.1.18と同じ。架空の値の作り方だけを直した。構造JSONの形式はv2のままだが、姓と名の区別や時刻の範囲を含むJSONは0.1.18以前では開けない。

## v0.1.20
導入と更新の動作は0.1.19と同じ。架空の値の作り方だけを直した。構造JSONの形式はv2のままだが、計算する列や分かれた住所を含むJSONは0.1.19以前では開けない。

## v0.1.21
- 実行ファイル（本体とランチャー）に、製品名、版、発行者名の情報を入れた。署名とWindowsの表示で、何のファイルか分かるようにするため。CIで版の一致を確かめる。
- 更新の取得に必要な空き容量を、一律320MBから「配布物の大きさの3倍と32MB」に変えた。足りないときは、必要な量を画面で伝える。0.1.20以前は理由を示さずに失敗する。
- 更新の確認と取得は、失敗したら1回だけやり直す。やり直しでも照合はすべて最初から行う。
- 署名の検証と、署名者が未設定なら自動適用しない規則は変えていない。

## v0.1.23
リポジトリの公開（本人の決定 2026-12-29）に合わせ、更新の確認と取得を作り直した。この節は、上のGitHub CLI、認証、Actionsの成果物による取得の記述に優先する。

- 配布元は `moyashimisosoup/sheet-forge` のReleasesだけ。タグは `vX.Y.Z-evaluation`、prerelease、公開済みのものに限る。
- Windows付属の `curl.exe` で、版の一覧とSetupを1つだけ取得する。HTTPS以外、`.curlrc`、証明書の検査を変える環境変数は使わない。GitHubへのログインと認証情報は使わない。
- GitHubが示す大きさとSHA-256に一致したときだけ保存する。未署名の評価版は専用のフォルダーに置き、利用者が自分で実行する。署名者が未設定なら自動適用しない規則は変えていない。
- 0.1.22以前は非公開の配布元しか受け付けないため、「更新を確認」では0.1.23を見つけられない。Setupを1回手動で実行する。
- 公開の手順: 開発ブランチのCIが成功したあと、`python tools/release.py 実行番号 説明.md` で下書きを作る。内容を確かめてから下書きを公開する。同じ版は置き換えない。

## v1.0.0
正式版はMicrosoft Storeだけで配る。`CHANNEL = "stable"` のときは、CIでSetupの導入、更新、削除の試験は続けるが、Setupを成果物として残さない。アプリ本体のzip（`SheetForge-1.0.0-stable-windows`）は、提出用MSIXの材料として7日間残す。`tools/release.py` も正式版では止まる。評価版を再び出すときは、`CHANNEL` を `evaluation` に戻した枝から作る。その場合は、名前が長くなった分、最小の窓で「更新を確認」が切れるので直す。
