#!/usr/bin/env python3
"""Log Script：parsing_ICV_Training_Data（範例，放在子資料夾裡）。

這一支只是用來示範「子資料夾」怎麼擺 —— `log_script/` 底下可以再分一層
資料夾分類，清單上會顯示成 `VUC_Validation/parsing_ICV_Training_Data.py`。

真正要做事的腳本複製 `show_summary.py` 改就好。
"""


def run(inputs):
    entry = inputs["log"]
    return "這是一支放在子資料夾裡的範例腳本。\n\nlog：%s\npattern：%s" % (
        inputs["log_path"],
        entry["info"]["pattern"]["name"] if entry["parsed"] else "（讀不出來）")
