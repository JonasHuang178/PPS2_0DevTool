#!/usr/bin/env python3
"""Jira Report Function 範本 —— 複製整個資料夾，改名成你要的樣式名稱。

一個資料夾就是一個報告樣式：

    function/<你的名稱>/
    ├── function.py   這一支，必須有 build_report()
    └── demo.png      畫面右側顯示的示意圖（讓人從圖上就選得出要哪一種）

資料夾名稱就是工具畫面上顯示的名稱。名稱前面加底線的資料夾（像這一個
`_template`）不會出現在清單上。

規則三條：

    1. 只回答一個問題 —— 把資料變成一段 HTML。不要讀檔、不要連網、不要碰
       憑證。你拿到的資料已經解析好了。
    2. 回傳一個**非空字串**。回傳 None 或其他型別，工具會指名是哪一個樣式
       出的問題並中止。
    3. 例外不用自己攔。拋出去工具會接住，訊息裡會帶上你的樣式名稱。

要知道 `inputs["export"]` 長什麼樣，最快的方法是按工具上的 Export JSON 匯出
一份看 —— 那一份和這裡拿到的是同一個形狀。
"""


def build_report(inputs):
    """回傳一段可以貼進 Jira 描述欄的 HTML。

    inputs["export"]     匯出文件（和 Export JSON 產出的那一份同形狀）
    inputs["log_paths"]  log 的完整路徑，順序與 export["logs"] 相同
    """
    document = inputs["export"]

    rows = []
    for entry in document["logs"]:
        info = entry["info"]
        rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
            % (entry["file"]["name"],
               info["device"]["name"],
               info["log"]["result"]))

    return ("<table>"
            "<tr><th>Log</th><th>Device</th><th>Result</th></tr>"
            "%s</table>" % "".join(rows))
