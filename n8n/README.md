# n8n/ —— 給 n8n 與那個 FA 系統叫的腳本

每個功能一個資料夾，**腳本和它的設定檔範本放在一起**。一個功能要佈署的東西就是
它資料夾裡的那一個 `.py` 加一份填好的 `.conf`，不必連著別的檔案一起複製。

| 功能 | 做什麼 |
|---|---|
| [`add_analysis_note/`](add_analysis_note/) | 一份 log + Confluence 上的規則 → AI 分析報告 → 可以往 Jira 貼的一段文字。四步，每一步可單獨跑 |
| [`attach_variadic_tables/`](attach_variadic_tables/) | Confluence 的兩張表 → PNG → 上傳到那張 Jira 單。`get` 收表、`run` 跑圖、`both` 兩步、不給子指令＝七步跑完 |

```
n8n/
├── samples/
│   └── fa_helper_fake.py              本機驗 host 模式用的假 fa_helper（兩支共用）
├── add_analysis_note/
│   ├── add_analysis_note.py
│   ├── add_analysis_note.conf.example
│   ├── README.md                      怎麼用
│   └── samples/
│       ├── example_page.md            「額外資訊表格怎麼填」的範例集（14 個例子）
│       └── make_example_page.py       上面那份的產生器
└── attach_variadic_tables/
    ├── attach_variadic_tables.py
    ├── attach_variadic_tables.conf.example
    └── README.md                      怎麼用
```

## 兩支共通的規矩

**設定檔優先、設定區墊底。** 真正的設定檔是那支 `.py` 旁邊的同名 `.conf`（範本是
`.conf.example`）。檔案不在不是錯誤，那時候就是 `.py` 最上面的設定區說了算。

**憑證填在 `.conf` 裡，不要填在 `.py` 裡** —— `.py` 會進版控，而 `.conf` 被
`.gitignore` 的 `n8n/**/*.conf` 擋住，也可以 `chmod 600`。

**host 模式靠 `fa_helper` 認。** 匯入得到 `fa_helper` 就是「在那個系統上」（不吃命
令列，單號和 log 都向它要）；匯不到就是本機，照命令列走。所以整條路徑在本機就測
得完 —— 把 [`samples/fa_helper_fake.py`](samples/fa_helper_fake.py) 改名成
`fa_helper.py` 放在腳本旁邊就行。

**`script_utils` 預設在腳本旁邊。** 那個系統上的佈署是「腳本和 `script_utils` 擺
在同一個資料夾」，所以預設對準那一邊；在專案原樹裡跑的時候會自己多掛一條
[`../../scripts`](../scripts/)，兩條都掛，誰在就用誰。要指到別的地方就填 `.conf`
裡的 `UTILS_PATH`。

**退出碼的語意**：`0` 成功、`1` 跑完了但不完整、`2` 什麼都沒產出。被 n8n 或 CI 叫
的時候，`attach_variadic_tables.py` 可以用 `--exit-zero` + `--result-json` 把狀態
改成讀那一行 JSON，不讀退出碼。

## 不在這裡的

| 要找的 | 在哪 |
|---|---|
| Qt 會呼叫的功能腳本 | [`scripts/`](../scripts/) |
| 開發用的命令列工具 | [`tools/`](../tools/) |
