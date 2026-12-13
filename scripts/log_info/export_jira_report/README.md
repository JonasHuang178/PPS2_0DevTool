# Export Jira Report

把清單上的 log 整理成一段可以貼進 Jira 描述欄的 HTML，必要時連 log 帶一份
JSON 打成一包 `.7z`。

```
export_jira_report/
├── log_info_plan_jira_report.py     入口腳本：算壓縮檔的建議檔名（工具的，使用者不碰）
├── log_info_export_jira_report.py   入口腳本：產生報告與壓縮包（工具的，使用者不碰）
└── function/
    └── Normal/         {export_jira_report.py, demo.png, input.txt}
```

## Jira Report Function

要做一個新的樣式，**複製 `Normal/` 改**；不想讓它出現在清單上的話，資料夾
名稱前面加底線。

**一個資料夾就是一個報告樣式**，資料夾名稱就是畫面左欄顯示的名稱。沒有註冊
表要維護 —— 多一份註冊表就多一個「資料夾加了但沒出現」的失敗方式，而那種
失敗沒有任何錯誤訊息。

| 檔案 | 必要 | 做什麼 |
|---|---|---|
| `export_jira_report.py` | 是 | 實作 `build_report(inputs)`，回傳一段非空字串 |
| `demo.png` | 否 | 畫面右欄的示意圖 —— 讓人看圖就選得出要哪一種 |
| `input.txt` | 否 | 有這個檔案，Export Argument 裡就多一格輸入。**第一行是標籤**（例如 `Gitlab Repo Path`），其餘行是底下的說明（可以不寫） |

缺 `export_jira_report.py` 的資料夾**仍然會列出來**（灰字，Export 停用）：整個跳過的
話，使用者會以為工具沒看到他的資料夾，而真正的原因他不會想到。

### `build_report(inputs)`

```python
def build_report(inputs):
    document = inputs["export"]      # 匯出文件，和 Export JSON 產出的同形狀
    paths    = inputs["log_paths"]   # log 的完整路徑，順序與 document["logs"] 相同
    jira     = inputs["jira"]        # 查 Jira（見下）
    gitlab   = inputs["gitlab"]      # 組 GitLab 連結（見下）
    argument = inputs["argument"]    # 畫面上 Function Argument 那一格（見下）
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

### `inputs["argument"]`

有些值 log 裡沒有、設定檔也不該管 —— 典型的是 Normal 要的 GitLab 專案路徑：
log 只記了 branch 與 SHA，沒有記它們屬於哪一個 repo。這種值由**整理 log 的
那個人**在畫面上填。

樣式資料夾裡放一個 `input.txt`，Export Argument 裡就多一格輸入。**檔案的第一
行就是那一格的標籤**（寫給使用者看的，所以寫人話，不要寫變數名）：

```
Gitlab Repo Path
```

沒有這個檔案的樣式不顯示那一格 —— 不需要輸入的樣式不該在畫面上留一格空白
讓人猜要填什麼。

那一格的**預設值**寫在 `export_jira_report.py` 最上面，名稱固定：

```python
ARGUMENT_DEFAULT = "Jonas_Huang/pps2-pattern"
```

對話框開啟時工具會讀這一行填進去，使用者可以當場改掉。只認單引號或雙引號的
一行字串（後面可以接註解），認不出來就當作沒有預設值。名稱固定是因為工具得
先知道去找什麼 —— 每個樣式自己取名的話，等於每個樣式都要再登記一次。

工具不解讀那一格的內容，前後空白去掉之後原樣交給 `build_report()`。使用者
沒填就是空字串，所以**空字串要有合理的行為**（Normal 的做法是不產生那兩個
連結，表格其餘部分照舊），不要拿它去組一個半截的網址。

使用者改過的值只記在這次執行期間（切換樣式、關掉對話框再開都還在，關掉工具
就沒了，下次再開又是 `ARGUMENT_DEFAULT`）。清空也算改過 —— 把預設值刪掉是
一個決定，切出去再切回來不會把它變回來。

CLI 直接呼叫（沒有畫面）時 `argument` 是空字串，所以樣式裡還是要自己退回
`ARGUMENT_DEFAULT`，Normal 的寫法是 `inputs["argument"].strip() or ARGUMENT_DEFAULT`。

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
