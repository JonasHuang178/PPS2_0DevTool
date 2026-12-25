# Log Script

log 清單上**任一份** log 按右鍵 → `Execute Log Script` → 跳出清單，左邊選
一支、右邊看它在說什麼、按 Execute。腳本回傳的字串顯示在結果視窗裡。

```
log_script/
├── parsing_VariadicTable.py
├── parsing_VariadicTable_Highlight.py
└── <你的分類>/                          可以再分一層資料夾
    └── <你的腳本>.py
```

**一支 .py 就是一個腳本**，檔名就是清單上顯示的名稱 —— 沒有註冊表要維護。
多一份註冊表就多一個「檔案加了但沒出現」的失敗方式，而那種失敗沒有任何
錯誤訊息。

- 子資料夾**只往下找一層**（總共兩層：根目錄 + 一層資料夾），清單上顯示成
  `<子資料夾>/<腳本>.py`。**再深的不會出現在清單上** —— 那條路徑會長到看不
  懂，而分類一層就夠了。
- `_` 開頭的檔案與資料夾不列出來（範本、`__pycache__` 那類）。

## 每一支都要有 `DESCRIPTION`

對話框右邊顯示的就是腳本裡的這個變數，寫給使用者看：

```python
DESCRIPTION = """把 log 裡的 Variadic Table 抓出來，每一張存成一張 PNG。

輸出：<log 的資料夾>/output/<腳本>/<pattern 名稱>/VariadicTable_<標題>.png
"""
```

和 docstring 分開：docstring 是寫給**改這支腳本的人**看的（規則、取捨、
邊角案例），`DESCRIPTION` 是寫給**按下去的人**看的 —— 它會做什麼、產出什麼、
需要什麼。兩者混用的話，對話框右邊會變成一篇設計說明。

沒寫 `DESCRIPTION` 的話會退而顯示開頭的 docstring，再沒有就顯示一句「這一支
沒有寫 DESCRIPTION」—— 能跑，但清單上那一支等於沒有自我介紹。

說明和程式在同一個檔案裡，所以改了程式忘了改說明的那種不一致不會發生。

要做一個新的，**複製一支現成的改**。

## `run(inputs)`

一次選了好幾份 log 的時候，`run()` **還是一份一份叫** —— `inputs` 的形狀一個
字都沒變，所以腳本不用管使用者選了幾份。整批跑在同一個 Python 行程裡（解析也
只做一次），一份失敗不會拖垮其他份。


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
| `script_name` | 這支的檔名（去掉 `.py`）|
| `script_relpath` | 它在 `log_script/` 底下的相對路徑（去掉 `.py`），例如 `VUC_Validation/parsing_ICV`。**要產檔案時用這個** —— 不同子資料夾裡的同名腳本才不會寫到同一個地方 |
| `script_path` | 這支的完整路徑 |
| `jira` | 查 Jira 用的小物件（沒設定時 `search()` 回空清單）|
| `gitlab` | 組 GitLab 連結用的小物件 |

三條規則，和報告樣式同一套（見
[`../export_jira_report/README.md`](../export_jira_report/README.md)）：

1. **只回答一個問題** —— 把那一份 log 變成一段文字。不讀設定、不碰憑證。
2. **回傳非空字串**。回傳 `None` 或其他型別，工具會指名是哪一支並中止，
   而不是把 `None` 四個字顯示給人看。
3. **例外不用自己攔**。拋出去工具會接住，訊息裡會帶上腳本名稱。

解析不出來的 log 也會交給腳本（`entry["parsed"]` 是 `false`）—— 「這份讀不
出來」往往正是使用者想用腳本查的事，先擋掉的話那條路就斷了。

## 每一支都要有一份同名的 `.md`

一支腳本的說明寫在它旁邊的 `<檔名>.md` 裡：用法、條件、可以改的常數、產
出去哪裡。放在同一個資料夾、同一個名字，點到 `.py` 就找得到它。

**每一份都要能單獨看完**，不要寫成「其餘同某某」—— 兩支腳本像歸像，要用
的人是來查「這一支怎麼用」的，不該為了一個輸出路徑再跳去另一份。兩份重
複沒關係，改到共通行為時兩份一起改。

（為什麼不是各自一個 `README.md`：同一個資料夾放不下兩個同名檔案。這一份
`README.md` 是機制說明和索引，單支的細節在它自己那一份。）

`DESCRIPTION` 和 `.md` 分工不同：`DESCRIPTION` 是在工具裡選到它的當下，右
邊那一格要讓人判斷「是不是這一支」的幾行字；`.md` 是真的要用、要改它的時
候看的。

## 現成的

| 腳本 | 做什麼 | 說明 |
|---|---|---|
| `parsing_VariadicTable.py` | 把 main 區段裡的 Variadic Table 抓出來，每一張存成一張 PNG 和一份同名的純文字 | [`parsing_VariadicTable.md`](parsing_VariadicTable.md) |
| `parsing_VariadicTable_Highlight.py` | 同上，但符合條件的整列在圖上會有底色；工具吃預設，要客製就自己跑命令列 | [`parsing_VariadicTable_Highlight.md`](parsing_VariadicTable_Highlight.md) |
