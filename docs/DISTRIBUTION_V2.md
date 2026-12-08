# 配布・更新 v0.1.1
v0.1.0のSetup lifecycle CI 47946288931 全ジョブ成功。今回: stable launcher、pending/active/previous registry、合成起動試験後active切替、起動直後終了時に前版へ復帰（タイムアウトで生存中のプロセスは強制終了しない）、固定Private repoの評価版release確認・取得、GitHub CLI既存認証、サイズ・SHA256・署名pin・製品・版を検査。オンライン自動確認は既定OFF、明示同意後、Excel未ロード時だけ。自動適用ではなく利用者確認後にSetup起動。GH CLIはProgram Filesへの別途導入・認証が必要。PATをアプリが読まない。公開feedなし。
署名pinは空欄でfail closed。未署名評価版は手動Setupのみ。署名済みPrivate prereleaseの作成、実認証接続、署名済みA→B適用、実機、実ネットワーク隔離、独立署名manifest、同一ユーザーによる改ざん対策は未検収。CIでSetup直接導入・更新・旧版保持・失敗候補拒否・削除保護を検証する。正式署名/公開/権限変更は別工程。実データ利用不可。

追加: --repairは合成起動試験で旧版を確認して復帰、高水位版番号は保持。CI専用の一時自己署名鍵によるAuthenticode実検査・破損拒否を追加。CI用鍵は製品に埋め込まない。署名済みSetupの直接導入とアプリ内署名検証は別の検査であり、実際のPrivateオンライン更新全経路の検収とは区別する。

署名済みPrivate draft用のworkflow_dispatchを追加。main + sheet-forge-signing environment、pin一致・PFX adapter・timestamp必須、app/launcher/Setup/uninstaller署名、checksum、Private draft限定。実際のApp Factory署名providerがPFX非対応ならadapterを交換。保護environment/証明書/pin/秘密値は未設定、実行していない。CIの一時自己署名鍵は製品に混入させない。

2026-12-08 09:23 JST: CI 47952976004 confirmed authentic test signer pin and numeric 0.1.2 match; Inno Setup pads ProductName with ASCII spaces. Normalize only trailing ASCII space before exact product match; reject leading/other whitespace and other names. Actual signed production release remains disabled.
