# Export Jira Report

把清單上的 log 整理成一段可以貼進 Jira 描述欄的 HTML，必要時連 log 帶一份
JSON 打成一包 `.7z`。

```
export_jira_report/
├── log_info_export_jira_report.py   入口腳本：產生報告與壓縮包（工具的，使用者不碰）
├── log_info_update_jira.py          入口腳本：把報告寫進 issue（工具的，使用者不碰）
└── function/
    ├── Normal/                {export_jira_report.py, demo.png}
    ├── Normal_FW_Compare/     {export_jira_report.py, demo.png}
    ├── Validation/            {export_jira_report.py, demo.png}
    └── Validation_FW_Compare/ {export_jira_report.py, demo.png}
```

## Jira Report Function

現成的三個：`Normal`（同一個 FW、很多隻 pattern，依 category 分頁）、
`Validation`（Normal 加上 CFW / MST 兩組判定），以及它們的 **FW Compare**
版本 `Normal_FW_Compare` 與 `Validation_FW_Compare`（**同一隻 pattern 跑很多個
FW 版本**，依 pattern 分頁，每一列是一個 FW 版本）。

要做一個新的樣式，**複製一個現成的改**；不想讓它出現在清單上的話，資料夾
名稱前面加底線。

**一個資料夾就是一個報告樣式**，資料夾名稱就是畫面左欄顯示的名稱。沒有註冊
表要維護 —— 多一份註冊表就多一個「資料夾加了但沒出現」的失敗方式，而那種
失敗沒有任何錯誤訊息。

| 檔案 | 必要 | 做什麼 |
|---|---|---|
| `export_jira_report.py` | 是 | 實作 `build_report(inputs)`，回傳一段非空字串 |
| `demo.png` | 否 | 畫面右欄的示意圖 —— 讓人看圖就選得出要哪一種 |

缺 `export_jira_report.py` 的資料夾**仍然會列出來**（灰字，Export 停用）：整個跳過的
話，使用者會以為工具沒看到他的資料夾，而真正的原因他不會想到。

### `build_report(inputs)`

```python
def build_report(inputs):
    document = inputs["export"]      # 匯出文件，和 Export JSON 產出的同形狀
    paths    = inputs["log_paths"]   # log 的完整路徑，順序與 document["logs"] 相同
    jira     = inputs["jira"]        # 查 Jira（見下）
    gitlab   = inputs["gitlab"]      # 組 GitLab 連結（見下）
    repo     = inputs["gitlab_repo_path"]   # 畫面上那一格填的專案路徑（見下）
    only     = inputs["only_failed"]        # 手上這幾份是不是篩過的（見下）
    return "<table>…</table>"
```

三條規則：

1. **只回答一個問題** —— 把資料變成一段 HTML。不讀檔、不自己開連線、不碰
   憑證。拿到的資料已經解析好了；要查 Jira 用 `inputs["jira"]`。
2. **回傳非空字串**。回傳 `None` 或其他型別，工具會指名是哪一個樣式出的問題
   並中止，而不是把 `None` 四個字顯示給使用者貼進 Jira。
3. **例外不用自己攔**。拋出去工具會接住，訊息裡會帶上樣式名稱。

`inputs["export"]` 長什麼樣，最快的方法是按畫面上的 **Export JSON** 匯出一份
來看 —— 那一份和這裡拿到的是同一個形狀（見
[`docs/log-info/cli.md`](../../../docs/log-info/cli.md)）。

### `inputs["only_failed"]`

畫面上 `Only failed log` 有沒有勾。勾了的話 `inputs["export"]` 裡**只剩判定
為 Fail 的那幾份** —— 樣式拿到的是篩過的一批。

**報告裡任何「幾分之幾」「通過率」都要把這件事講出來**，不然讀報告的人會
把它當成整輪測試的數字。Validation 的做法是在 Total Passed 那一列後面接一
段 `(only failed log)`。沒有統計數字的樣式（例如 Normal）用不到這個值。

### `inputs["gitlab_repo_path"]`

GitLab 專案路徑（`群組/專案`），由**整理 log 的那個人**在對話框 Export
Argument 的 `Gitlab Repo Path` 那一格填。log 裡沒有這個值 —— 只記了 branch
與 SHA，沒記它們屬於哪一個 repo —— 設定檔也不該管，因為那是整個部署共用的。

那一格的**預設值**寫在 `export_jira_report.py` 最上面，名稱固定：

```python
GITLAB_REPO_PATH = "Jonas/Example"
```

對話框開啟時工具讀這一行填進那一格，使用者可以當場改掉。只認單引號或雙引號
的一行字串（後面可以接註解），認不出來就當作空的。名稱固定是因為工具得先
知道去找什麼 —— 每個樣式自己取名的話，等於每個樣式都要再登記一次。

**最後用的一定是那一格裡的字**，常數只決定它一開始長什麼樣。空字串是正常的
（使用者把它清掉了），所以**空的要有合理的行為** —— Normal 的做法是不產生
那兩個連結，表格其餘部分照舊，而不是組出一個半截的網址。

使用者改過的值只記在這次執行期間（切換樣式、關掉對話框再開都還在，關掉工具
就沒了）。清空也算改過 —— 把預設值刪掉是一個決定，切出去再切回來不會把它
變回來。

沒有畫面的 CLI 呼叫根本不會有 `gitlab_repo_path` 這個鍵，那種情況才退回常數
（Normal 是這樣寫的）。

### `inputs["jira"]` / `inputs["gitlab"]`

伺服器位址與權杖由工具從設定檔取好綁進去，樣式只出 JQL：

```python
issues = jira.search('Summary ~ "PPS2_E27T_RDT"', fields="summary,created")
url    = jira.browse(issues[0]["key"])       # https://jira…/browse/PROJ-123

REPO = "group/project"                              # 寫在樣式最上面
branch_url = gitlab.tree(REPO, "release/2.0")       # …/-/tree/release/2.0
commit_url = gitlab.commit(REPO, "0011…-dirty")     # …/-/commit/0011…（-dirty 去掉）
```

| | 需要的設定鍵 | 沒設定時 |
|---|---|---|
| `jira` | `Jira_Server_URL` + `Jira_Access_Token`（`Jira_Verify_SSL` 選填，預設驗證） | `search()` 回空清單、`browse()` 回空字串 |
| `gitlab` | `Gitlab_Server_URL`（**專案路徑由樣式自己給**，不在設定檔裡） | 兩個方法都回空字串 |

**一次匯出送一句，不要一筆送一句。** Jira 的搜尋是整台機器共用的資源，一個
pattern 送一句的話，二十份 log 就是幾十趟，慢而且吵。把名稱用 `OR` 串起來一次
撈回來，再在本地分辨哪一筆是要的：

```python
jql = " OR ".join('Summary ~ "%s"' % name for name in names)   # 名稱先去重
issues = jira.search(jql, fields="summary,created,issuetype", max_items=2000)
```

名稱太多時分批（`Normal` 是 25 個一句）—— JQL 走的是網址參數，太長會被伺服器
或中間的代理擋下來，而那種錯誤看起來像「Jira 掛了」。`max_items` 也記得給：
名稱很常見時 `~` 會撈回一大堆，沒有上限的話這一步會翻頁翻到天荒地老。

撈回來之後**在本地比對**，不要全信 Jira 的 `~` —— 它會斷詞，`PPS2_E27T_RDT`
可能撈回只對上其中一個詞的單，連過去是另一個 pattern 的單比沒有連結更糟。

兩者都有 `.configured` 可以先問。**沒設定不是錯誤** —— 連結是報告的加分項，
沒有連 Jira 的部署照樣該產得出報告，所以回空值而不是拋例外。真正呼叫失敗
（權杖過期、連不上）會拋出來，那是設定壞了，不是「這一筆查不到」。

權杖不會出現在 `inputs` 裡的任何地方：樣式是使用者自己編輯的檔案，而一個
拿得到的權杖遲早會被印進某個除錯訊息。

值記得轉義：log 裡的內容是從別人的機器上讀出來的文字，裡面出現 `<` 的那一天，
整張表會從那一格開始變成一團亂碼。`Normal/export_jira_report.py` 裡有一個 `_escape()`
可以抄。

## Export Argument

| 選項 | 行為 |
|---|---|
| `Save as .7z` | 把 log 與一份 `log_info.json` 打包。需要設定檔的 `Function / Log Info / SevenZip_Exe_Path`；沒設定或檔案不在時這一項停用，原因寫在 tooltip 上 |
| `Only failed log` | 只收判定為 `[Test Fail]` 的 log。**表格、JSON、壓縮包三者用同一組** —— 只篩其中一個的話，「拿這包重新產生同一張表」立刻不成立。解析不出判定的 log 一併剔掉 |

壓縮包裡只有 `log_info.json` 與那幾份 log（保留子目錄層級），**不記錄是哪一個
樣式產生的**：拿到這包的人不需要知道，要重新產生報告的話他用工具再跑一次。

建議檔名：

```
parsed-logs_<Function>_<Version>-<Minor>_<yyyymmdd_HHMM>.7z
parsed-logs_Summary_Table_EDFM10.3-000057_20260123_1530.7z
```

機種版本進檔名，所以**一次匯出的 log 必須是同一組 Version / Minor**；不是的
話在使用者挑存檔位置之前就失敗（`JIRA_DEVICE_MISMATCH`），不會挑一個寫進
檔名 —— 拿到這包的人會以為整包都是那個版本，而沒有任何地方會告訴他不是。

## 為什麼是兩支入口腳本

存檔對話框必須在開工之前出現（它是按下 Export 的直接反應），但建議檔名裡的
機種版本只有解析過才知道。所以「算檔名」被切成 `log_info_plan_jira_report.py`
先跑一次；沒勾 `.7z` 的時候那一支根本不會被呼叫。

兩支都會做機種版本一致性檢查，而且第二支會重新解析一次 —— 把第一支的結果
傳給第二支的話，傳遞用的格式就成了第三種形狀，而它和匯出文件不一致的那一天
不會有任何錯誤訊息。解析是純函式，重跑得到的是同一份結果（六份 sample 全部
跑完約 70 ms）。

## 失敗代碼

| 代碼 | 意思 |
|---|---|
| `JIRA_NO_LOGS` | 清單是空的 |
| `JIRA_NO_FAILED_LOGS` | 勾了 `Only failed log`，但一份 Fail 都沒有 |
| `JIRA_DEVICE_MISMATCH` | 清單上的 log 機種版本不一致 |
| `JIRA_FUNCTION_NOT_FOUND` | 指定的樣式資料夾不存在 |
| `JIRA_FUNCTION_FAILED` | 使用者的 `export_jira_report.py` 匯入失敗、執行失敗、或回傳不對 |
| `JIRA_ARCHIVE_FAILED` | 7z 沒設定／不存在／執行失敗，或要打包的 log 不見了 |

## Update to Jira

結果視窗上那顆按鈕（`log_info_update_jira.py`，action `update_jira`）。

| | |
|---|---|
| 設定鍵 | `Jira_Server_URL`、`Jira_Access_Token`（兩個必填）、`Jira_Verify_SSL`（選填）|
| 參數 | `issue_key`（必填）、`content`（必填，就是剛產好的那段 HTML）、`archive_path`（選填）|
| 回傳 | `issue_key` / `issue_url` / `attached` |

做的事：讀回那張單現有的 description，寫回去的是 **`新報告` + 換行 + `原本的`**。
**不覆蓋** —— 那上面可能是別人寫的，而 REST 寫進去的東西沒有「上一版」可以還原。

`archive_path` 非空時，描述更新成功之後再把那包 `.7z` 上傳成附件。附件失敗
不把整件事報成失敗：報告已經在單上了，報失敗會讓使用者再按一次，結果是第二段
一模一樣的報告。

這一支**不是可重入的**：跑兩次就是兩段報告、兩個附件。它由使用者按鈕觸發，
每按一次就是他要再送一次，所以不去猜「是不是已經送過了」—— 猜錯的那一次會
讓使用者以為送出去了，而實際上沒有。
