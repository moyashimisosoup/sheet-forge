# 個人でMicrosoft Storeに出す条件（2026-12-29 調査）

公式のページと契約書を読んだ結果。登録、名前の予約、提出は実行していない。

## 分かったこと

| 項目 | 内容 | 出典 |
|---|---|---|
| 費用 | 登録無料。入口は https://storedeveloper.microsoft.com だけ。ほかの入口では旧い手順になる | 1 |
| 本人確認 | 政府発行の身分証と自撮り | 1 |
| 個人で登録できる条件 | 配布が仕事、商売、職業に関係しないこと。趣味、学校、個人の活動は対象 | 2、3 |
| 後からの変更 | 個人から会社へは変えられない。国と地域も変えられない | 2、4 |
| 使うアカウント | 個人のMicrosoftアカウント | 2 |
| 名前の予約 | 公開の3か月前から。3か月使わないと解除される | 5 |
| 審査 | 最大3営業日。更新のたびに審査がある | 6、7 |
| 署名 | MSIXはMicrosoftが署名する | 6 |
| プライバシーポリシー | Win32とDesktop Bridgeの製品は常に必要 | 8 |
| 画面の画像 | 1枚以上、1366×768以上のPNG。用意した4枚（1618×1140）は条件を満たす | 9 |
| 公開範囲 | 検索に出さず直接リンクだけにもできる。一度一般公開すると、限定公開には戻せない | 10 |
| 完成度 | 機能がすべて動くこと。評価版を名指しした規則は見つからない | 8 |
| 公開される情報 | 発行者表示名。サポート用に登録したメールアドレスは、Storeに表示されることがある | 3、4 |
| オープンソース | 使える。ライセンスの条件を守る責任は出す側にある。利用者向けの使用許諾は自分のものを付けられる | 3（4章） |

## 更新の自動提出（App Factoryとの接続）

- GitHub Actionsから、無料アプリの更新を提出できる（7）。
- 最初の提出は、Partner Centerで手動で行う。
- 個人のMicrosoftアカウントでは動かず、Microsoft Entra IDが要る。Partner Centerから追加費用なしで作れる。
- 秘密値が要る。権限をアプリごとに絞れるという記載はない。1つの秘密値が全アプリに及ぶ前提で、置き場所を決める。

## 未確認

- 日本が対象に含まれること（「約200の市場」とだけ書かれている）。登録画面で確かめる。
- 発行者表示名に本名以外を使えるか。
- 住所や氏名がStoreに出る条件（EUの表示義務を含む）。
- 個人の本人確認にかかる日数。
- 個人の登録で、Entra IDの関連付けと自動提出が使えるか。
- AGPLのアプリ（PDF Works）と、Storeの契約の相性。

## 出典

1. https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer
2. https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account
3. App Developer Agreement 8.11 https://go.microsoft.com/fwlink/?linkid=528905
4. https://learn.microsoft.com/en-us/windows/apps/publish/get-started
5. https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/reserve-your-apps-name
6. https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/app-certification-process
7. https://learn.microsoft.com/en-us/windows/apps/publish/msstore-dev-cli/github-actions
8. https://learn.microsoft.com/en-us/windows/apps/publish/store-policies （10.1.2、10.5.1）
9. https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/screenshots-and-images
10. https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/visibility-options
