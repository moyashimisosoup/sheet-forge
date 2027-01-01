# 署名と配布の方式（2027-01-01 時点）

署名、アカウント登録、有料契約、main統合、公開は本人の承認が必要。リポジトリは公開（本人の決定 2026-12-29）。

本人の決定（2027-01-01）: Microsoft Storeだけで、正式版「Dummy Table Maker」1.0.0を無料で一般公開する。個人の登録と名前の予約は済んだ。提出はまだしていない。

## 推奨: Microsoft Store（MSIX）

個人の登録は無料で、Storeに出したMSIXにはMicrosoftが署名し直す。証明書の購入、鍵の保管、更新の仕組みの運用が要らない。

| 方式 | 費用 | 日本の個人 | Sheet Forgeでの課題 |
|---|---|---|---|
| Microsoft Store（MSIX） | 登録無料 | 使える（2027-01-01に登録済み） | 審査がある。職場のPCでStoreが禁止されていると入れられない |
| SSL.com の個人向け証明書とクラウド署名 | 署名サービスが年180ドルから。証明書代は別（未確認） | 国の条件は未確認 | 証明書は最長458日。更新のたびに、アプリに固定した署名者の値が変わる |
| Azure Artifact Signing | 月9.99ドルから | 使えない（個人は米国とカナダだけ） | 法人なら日本も対象 |
| SignPath Foundation | 無料 | 国の条件は記載なし（未確認） | 全部品がOSI承認のライセンスであること、署名したい形での公開が済んでいること、GitHubとSignPathの多要素認証、署名方針の掲載、公開ごとの手動承認が条件。評判も審査され、受理の保証はない。署名者名は「SignPath Foundation」になる |
| Certum Open Source Code Signing | クラウド版49ユーロ（2026-12-29の表示） | 国の条件は記載なし（未確認） | 本人の氏名が証明書に載る。身分証と請求書が要る。オープンソースが条件。CIから自動で署名できるかは未確認 |

Setupに署名しても、新しいファイルは評判がたまるまでSmartScreenの警告が出ることがある。EV証明書でも同じ。Storeから入れる場合は出ない。

出典:
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation
- https://shop.certum.eu/open-source-code-signing-on-simplysign.html
- https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/choose-distribution-path
- https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/visibility-options
- https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart
- https://www.ssl.com/faqs/which-code-signing-certificate-do-i-need-ev-ov/
- https://www.ssl.com/guide/esigner-pricing-for-code-signing/
- https://signpath.org/terms

個人で出すときの条件と未確認の点は [store/INDIVIDUAL.md](store/INDIVIDUAL.md) にまとめた。

## 配る相手を絞る方法（Store）

- 限定公開（Private audience）: 指定した人だけが見られる。相手には個人のMicrosoftアカウントが要る。職場や学校のアカウントは使えない。
- 直接リンクだけ: 検索には出ないが、リンクを知っている人は入れられる。

## 用意したもの

- `tools/msix.py`: ビルドしたアプリからMSIXの中身を作る。
- `installer/pack-msix.ps1`: 中身とアイコンの索引をまとめ、署名前のMSIXを作る。製品IDの3つの値を渡せば、提出用も同じ手順で作れる。
- `docs/store/`: 掲載文とプライバシーポリシーの下書き。
- `tools/store_shots.py`: 掲載用の画像を、内蔵の架空の見本から作る。
- 評価版の表示は `sheet_forge/version.py` の `CHANNEL` だけで切り替わる。
- `installer/verify_msix.ps1`: CIの使い捨て環境だけで、一時的な証明書で署名し、導入、パッケージ内の自己検査、スタートメニューからの起動、削除を確かめる。
- Storeから入れたアプリは、自分では更新を確認せず、配布元とも通信しない。更新はStoreが行う。
- 必要な権限は `runFullTrust`（通常のデスクトップアプリとして動く権限）だけ。申請時に理由の説明が要る。

## 本人の作業（Storeを選ぶ場合）

1. https://storedeveloper.microsoft.com から個人で登録する。本人確認に身分証と顔写真を使う。
2. Partner Centerで「Dummy Table Maker」の名前を予約する。
3. 「製品ID」の3つの値（Identity/Name、Publisher、PublisherDisplayName）を、最終MSIXを作るときに手元で入力する。リポジトリ、CIのログ、引き継ぎの文書には書かない。

1と2は済んだ（2027-01-01）。

## 公開までに決めること

- 実データでの安全性の受け入れ。正式版のコードでは案内を外してあるため、受け入れが済むまで提出しない。
- 配る市場、プライバシーポリシーの掲載先、問い合わせ先。案は [store/LISTING.md](store/LISTING.md) にある。
- Setup版を使っているPCからの移行。Store版は別のアプリとして入る。設定を引き継ぐかは実機で確かめる。

## Setup版の署名について

始める前に、GitHubの環境 `sheet-forge-signing` を作り、承認者を設定する。まだ作っていない。リポジトリが公開なので、署名済みのSetupは、下書きを公開する前でもActionsの成果物として取得できる。保存期間は1日にした。署名者を設定したあとは、未署名のSetupを配布ページに載せない（`tools/release.py` は止まる）。

`signed-release.yml` は、証明書のファイル（PFX）を秘密値として預かる前提で作ってある。公的な証明書は、USBトークンかクラウドに鍵を置いて発行されるため、この前提のままでは使えない。SSL.comなどを選ぶ場合は、次の2点を変える。

- 署名の実行を、クラウド署名の道具に置き換える。`installer/sign-file.ps1` は証明書ストアの証明書を指定して署名するので、ストアに証明書を見せる道具があれば流用できる。
- 署名者の確かめ方を、証明書そのものの固定から、更新後も変わらない値に変える。検証の規則が変わるため、本人の承認が必要。
