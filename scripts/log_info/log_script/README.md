# Log Script

log 清單上**任一份** log 按右鍵 → `Execute Log Script` → 選一個腳本。腳本
回傳的字串直接顯示在結果視窗裡。

```
log_script/
└── Show Summary/        {log_script.py}
```

**一個資料夾就是一個腳本**，資料夾名稱就是選單上顯示的名稱 —— 沒有註冊表要
維護。多一份註冊表就多一個「資料夾加了但沒出現」的失敗方式，而那種失敗沒有
任何錯誤訊息。底線開頭的資料夾不列出來；缺 `log_script.py` 的**整個不列**
（選單上沒有「停用但看得見」的空間，報告樣式那邊才有）。

要做一個新的，**複製 `Show Summary/` 改**。

## `run(inputs)`

```python
def run(inputs):
    entry = inputs["log"]        # 那一份 log 的解析結果
    path  = inputs["log_path"]   # 它的完整路徑
    return "要顯示的文字"
```

| `inputs` 的鍵 | 內容 |
|---|---|
| `log` | 那一份 log 的解析結果，**和 Export JSON 裡的每一筆同形狀**（`file` / `parsed` / `found` / `info`）|
| `log_path` | 那一份 log 的完整路徑 |
| `source_path` | 來源資料夾 |
| `jira` | 查 Jira 用的小物件（沒設定時 `search()` 回空清單）|
| `gitlab` | 組 GitLab 連結用的小物件 |

三條規則，和報告樣式同一套（見
[`../export_jira_report/README.md`](../export_jira_report/README.md)）：

1. **只回答一個問題** —— 把那一份 log 變成一段文字。不讀設定、不碰憑證。
2. **回傳非空字串**。回傳 `None` 或其他型別，工具會指名是哪一個腳本並中止，
   而不是把 `None` 四個字顯示給人看。
3. **例外不用自己攔**。拋出去工具會接住，訊息裡會帶上腳本名稱。

解析不出來的 log 也會交給腳本（`entry["parsed"]` 是 `false`）—— 「這份讀不
出來」往往正是使用者想用腳本查的事，先擋掉的話那條路就斷了。
