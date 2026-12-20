# Log Info

讀 log 檔案、把其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

## 畫面

| 區塊 | 內容 |
|---|---|
| **Log list**（左） | 來源路徑底下整棵樹的 `.log` 檔案清單；右下角 Export JSON 與 Export Jira Report |
| **Pattern Info** | Author、Version |
| **Log Info** | Execute Time、Result |
| **Device Info** | Device Name、Capacity、Version、Minor、Model Number、Serial Number、Chip ID |
| **Git Info** | Pattern 分頁，有 Category、Branch、SHA |

右側所有欄位都是唯讀的顯示欄位。**在左邊清單點選一份 log，右側就填上那一份
的內容**；這個功能沒有「執行」鈕，選取本身就是操作。用鍵盤上下鍵移動選取也一樣。

值比欄位寬時（SHA、Chip ID）游標固定在開頭，完整內容在 tooltip 裡。

## Export JSON

把**清單上全部的** log 解析一遍，寫成一份 JSON。按下去會先跳存檔對話框，
預設檔名是 `log_info_YYYYMMDD_HHmm.json`、預設目錄是來源路徑。

匯出的是整份清單，不是選取的那一筆 —— 選取決定的是右側顯示哪一份，和匯出
是兩件事。清單是空的時候這個鈕是停用的。

檔案格式見 [`cli.md`](cli.md) 的 `log_info_export.py` 一節。裡面每一筆都含
**畫面上看得到的欄位，以及只記錄不顯示的那些**（階段判定、`tool_version`、
`build_date`、pattern 的 SHA）—— 那些當初就是為了記下來才抓的。

## log 清單的右鍵選單

清單上任一份 log 按右鍵（作用在**點到的那一筆**，不是選取的那一筆）：

| 項目 | 做什麼 |
|---|---|
| `Create Jira` | 問一次「要建嗎」，然後建一張新的 issue（標題、描述、專案、類型由模板決定），並把 log 上傳成附件 |
| `Update Jira` | 問一個 issue key，把那一份 **log 檔案上傳成附件**，再留一則 comment（內容由模板產生，裡面帶著附件的連結）。描述不動 |
| `Execute Log Script` | 跳出一個清單：左邊是 `scripts/log_info/log_script/` 底下的每一支 `.py`，右邊顯示那一支的 `DESCRIPTION`，按 Execute 跑。輸出顯示在共用的結果視窗裡 |

設定檔沒有 Jira（`Jira_Server_URL` / `Jira_Access_Token`）時，前兩項停用，
tooltip 寫出缺哪一個 —— 可按卻一定失敗，是把問題推到最後一步才爆。

三項都只是「問一句，然後跑一支腳本」：

| 選單 | 腳本 |
|---|---|
| `Create Jira` | `scripts/log_info/log_info_create_jira.py` |
| `Update Jira` | `scripts/log_info/log_info_comment_jira.py` |
| `Execute Log Script` | `scripts/log_info/log_info_run_log_script.py` + `log_script/*.py` |

**要改它們做什麼，改腳本就好** —— 模板、欄位、要不要附檔都在腳本最上面，
Qt 這一側不必重新編譯。新增一個 Log Script 也只是多一個 `.py`。

`Create Jira` **要先填 `log_info_create_jira.py` 最上面的 `PROJECT_KEY`**，
沒填的話按下去會得到一個說得出原因的錯誤，而不是把單建到猜的專案裡 ——
建錯專案的單不會自己消失。建單前會問一次（它不像 Update 那樣要自己打 issue
key，少了那道煞車）。

`Update Jira` 走 comment 而不是描述：一份 log 的東西插進整張單描述的最上面，
會把那張單的重點擠下去。整批匯出的結果視窗那顆 `Update to Jira` 才是改描述。

留言的內容由 `scripts/log_info/log_info_comment_jira.py` **最上面的模板**決定，
預設長這樣：

```
本次測試結果: FAIL
所使用的 FW Version 是: EDFM10.3-000057
log: [^sample_fail.log]
```

**留言欄吃的是 Jira 的 wiki markup**；`[^檔名]` 是它專給附件用的寫法 ——
Jira 自己去找同一張單上那個檔名的附件，所以附件之後被搬動也不會斷，網址裡
也不會帶著只有登入的人開得了的東西。

描述欄則存 HTML（整批匯出那顆 `Update to Jira` 送的就是一整段 HTML）。兩個
欄位格式不同，模板旁邊的 `LINE_BREAK` 與 `LOG_LINK_FORMAT` 就是為此留的。

順序是**先上傳再留言**：留言裡要放附件的網址，而那個網址要上傳完才知道。
上傳失敗就不留言 —— 留一則指向不存在的東西的言，比沒有留言更難查。

怎麼寫一個 Log Script：見
[`scripts/log_info/log_script/README.md`](../../scripts/log_info/log_script/README.md)。

## Export Jira Report / Export Confluence Report

兩顆鈕開的是**同一個對話框**，只有目的地不同：

| | Jira | Confluence |
|---|---|---|
| 樣式資料夾 | `export_jira_report/function/` | `export_confluence_report/function/` |
| 樣式裡的入口檔 | `export_jira_report.py` | `export_confluence_report.py` |
| 產出貼到哪裡 | Jira 描述欄的原始碼模式 | 頁面裡的 **HTML 巨集** |
| 結果視窗上那顆 | `Update to Jira`（可用）| `Update to Confluence`（還沒實作，停用）|

Confluence 那邊要貼進 HTML 巨集，是因為編輯器把貼上的 HTML 當成純文字；
分頁也是報告自己用 CSS 做的，不靠 Confluence 的 tabs 巨集（那種巨集沒辦法
用貼上的方式產生，而且不是每個部署都裝了那個 app）。

以下用 Jira 那一邊說明，Confluence 完全相同。


按下去開啟一個對話框：左欄選報告樣式，右欄顯示那個樣式的示意圖，底下的 Export Argument 裡是兩個匯出選項與
一格 Gitlab Repo Path。

| 區塊 | 內容 |
|---|---|
| 左欄 | **Jira Report Function** —— `scripts/log_info/export_jira_report/function/` 底下一個資料夾一個樣式，資料夾名稱就是顯示的名稱 |
| 右欄 | 那個樣式的 `demo.png`。看圖選要哪一種 |
| `Gitlab Repo Path` | GitLab 專案路徑（`群組/專案`），填了報告最上面的 Tool branch / Tool SHA 才連得過去，空的就只顯示文字。開啟時的預設值讀自樣式 `export_jira_report.py` 的 `GITLAB_REPO_PATH`，最後用的是那一格裡的字 |
| `Save as .7z` | 把那幾份 log 與一份 `log_info.json` 打包。需要設定檔的 `Function / Log Info / SevenZip_Exe_Path`，沒設定時這一項停用並在 tooltip 說明原因 |
| `Only failed log` | 只收判定為 `[Test Fail]` 的 log。表格、JSON、壓縮包三者用同一組 |

按下 Export 之後：勾了 `.7z` 的話先跳存檔對話框（預設檔名
`parsed-logs_<樣式>_<Version>-<Minor>_<時間>.7z`），跑完開一個結果視窗，
中間那一大塊就是要貼進 Jira 的 HTML，自己選取複製。

### `Update to Jira`

按下去會問一個 issue key，然後把報告**加在那張單 description 的最上面**
（新的 + 換行 + 原本的），原本的內容原封不動留在下面。這次有打包 `.7z` 的話
一併上傳成附件。

不覆蓋描述：那上面可能是別人寫的，而 REST 寫進去的東西沒有「上一版」可以
還原。輸入框本身就是確認 —— 它寫明會做什麼、目標要自己打，所以不再多跳一個
確認框。

描述更新成功之後附件才傳；附件失敗不會把整件事報成失敗（報告已經在單上了，
報失敗會讓人再按一次，結果是第二段一模一樣的報告）。

**一次匯出的 log 必須是同一組機種 Version / Minor**，不是的話會擋下來 ——
檔名上只寫得下一個版本，拿到那包的人會以為整包都是它。

報告的內容是**使用者自己的 `export_jira_report.py` 決定的**。怎麼寫一個樣式，見
[`scripts/log_info/export_jira_report/README.md`](../../scripts/log_info/export_jira_report/README.md)。

## log 的版面

**Device Info 的 7 欄規則已定案**：都在 `front_info`（檔案開頭那一段），每一欄
是「行首是鍵、接著冒號、取冒號後面」。

```
[Device Info]
DeviceName      : 0x5027
Capacity        : 1024 GB
Version         : EDFMB0.1
Minor           : 000102
ModelNumber     : SSD-E27T-1TB
SerialNumber    : 0123456789ABCDEF
Chip ID         : 98 3C 98 B3 76 D7 08 04
```

那個 `[Device Info]` 標頭**不參與比對** —— 規則只看行首的鍵。標頭在 sample 裡
純粹是給人看的。

其餘欄位的規則：

| 欄位 | 取值方式 |
|---|---|
| Pattern Info 的 Author / Version | **已定案**：`…-… - Author : …, Version : …(g…)` 那一行 |
| Log Info 的 Execute Time / Result | **已定案**：Result 吃結果區塊的 `[Test Pass ]` / `[Test Fail ]`，Execute Time 是 `Time : 開始 -> 結束` 相減的時長 |
| 各段的 Pre / Main / Post 判定（**只進 JSON，畫面不顯示**） | **已定案**：各段結束標記的 `Pass` / `Fail` 後綴。post 由 Exit Test 與 Create Server Result 彙總，任一個 Fail 就 Fail；整段沒跑到是 `Not Run` |
| Git Info 的 Category / Branch / SHA | **已定案**：`Binary(…) Version : …` 那一行 |

上面三條搜的範圍是 **`post` 開頭到檔案結尾** —— 收尾那一帶被分隔線切成好幾個
區塊（Dump register、Local log、結果區塊），那幾行落在哪一個區塊裡沒有意義，
而綁死在單一區段的話，版面一改就整批取不到。

結果區塊本身則是以**判定那一行為錨點**找的（往上、往下各取最近的一條分隔線），
不數第幾條 —— 中間夾幾個區塊都不影響。

畫面上 14 欄的規則**都定案了**，細節見 [cli.md](cli.md)。另外還有幾個取到但
不顯示的值（pattern 的 SHA 與名稱、git 的 component 與 build_date），只記錄
在 JSON 裡。

舊的「`[子段落]` 標頭 + `鍵 : 值`」猜測表（`SECTIONS`）因此空了。機制留著
沒刪：下一份長成那樣的 log 版面若出現，填那張表就能用。

讀 log 的能力放在 `script_utils/` 而不是這個功能底下，因為「讀 PPS log」是
一種技術能力，不是這個分頁的私有邏輯 —— CI、別的腳本、未來別的功能都可以
`from script_utils import pps_log_utils` 直接用。

解析規則刻意寬鬆，因為 log 是別的程式產生的：

| | |
|---|---|
| 不認得的段落與鍵 | 略過，不是錯誤 |
| 認得的段落裡缺的鍵 | 留空 |
| 大小寫與對齊用的空白 | 不影響比對 |
| 同一個鍵出現多次 | 後者覆蓋前者（log 通常是追加寫入的） |
| 段落外的鍵值行 | 略過 —— 執行紀錄那幾百行不會被誤收 |
| 無法以 UTF-8 解碼的位元組 | 以替代字元取代，不中止 |

## 來源路徑

這個功能**使用畫面上方共用的來源路徑欄位**，而那個值是各功能私有的：在這個分頁
改路徑不會牽動其他分頁，切回來時欄位會還原成這個功能自己的值（還原不算變更，
不會重新掃描）。

清單的內容是**來源路徑底下整棵樹的 `.log`，會遞迴**：

- 子目錄裡的 `.log` 一併收。log 常常一輪一個資料夾（依機台、依日期分），
  只掃最上面那一層的話，使用者把路徑指到「全部 log 的根目錄」會看到一個
  空清單，而那個目錄裡明明有幾百份 log。
- 清單上顯示的是**相對於來源路徑的路徑**（`run2/inner/deep.log`），不是
  檔名。遞迴之後同名檔案是常態，只顯示檔名會出現好幾列一模一樣的字。
  完整路徑在 tooltip 裡。
- 副檔名比對**不分大小寫**，`.LOG` 照樣收。Windows 的檔案系統本身就不分，
  只收小寫會讓使用者看不到自己明明放在那裡的檔案。
- **檔名最後一段是 `FAIL` 的那幾列是紅色粗體**（去掉副檔名、用 `_` 切開看
  最後一段，不分大小寫）。顏色與粗體一起上 —— 只有顏色的話，分不出紅綠的人
  在這個清單上看到的是一片一樣的字。判定在腳本端（看檔名，不開檔）：這一步
  只是列清單，開一百份 log 只為了決定顏色，會讓切換來源路徑從瞬間變成等好
  幾秒；真正的判定在右側欄位，那一份選到時才解析。
- 排序是**自然排序**：`run2.log` 排在 `run10.log` 之前，且不分大小寫。
  鍵是相對路徑，所以同一個子資料夾的檔案排在一起。排序在腳本端做，所以
  命令列拿到的順序與畫面上看到的相同。

## 已知行為

| 情況 | 行為 |
|---|---|
| 來源路徑為空 | 不呼叫腳本，清單直接清空（那會是一次注定失敗的呼叫） |
| 目錄裡沒有任何 `.log` | 成功，清單為空，不跳訊息框 |
| 來源路徑不是一個目錄 | 腳本回 FAIL，跳錯誤訊息框，清單清空 |
| 掃描失敗 | 清單清空 —— 保留失敗前的內容會讓使用者誤以為那是當前路徑的內容 |
| 切換到這個分頁 | 重新掃描一次 |
| 清單換掉（重新掃描） | 右側欄位清空 |
| 選到的 log 一個欄位都解析不出來 | 成功，欄位全空，不跳訊息框（那是「不是這個版面」，不是錯誤） |
| 解析失敗（檔案不存在等） | 欄位清空並跳錯誤訊息框 |

## 不開 Qt 怎麼跑

見 [`cli.md`](cli.md)。
