#!/usr/bin/env python3
"""Log Info 的功能專屬定義。

只有「這個功能自己的東西」放在這裡。log 的版面與解析**不在**這裡 ——
那是 `script_utils/pps_log_utils.py`，因為「讀 PPS log」是一種技術能力，
不是這個分頁的私有邏輯：CI、別的腳本、別的功能都會想要同一個東西。

    from script_utils import pps_log_utils
    info, found = pps_log_utils.parse_file(path)
"""

__all__ = ["FEATURE_NAME", "FEATURE_VERSION", "SOURCE_SUFFIX",
           "EXPORT_SCHEMA_VERSION"]

# 這個功能的名稱與版號。入口腳本共用這一份。
#
# 版號規則見 docs/contributing.md 的「版號」一節 —— 那裡是唯一的來源，這裡只放值。
#
# 這個功能的畫面產出不會脫離產生它的環境，所以版號沒有一份報告可以承載 ——
# 入口腳本因此在開始時把它記進診斷輸出，那是唯一看得到它的地方。
FEATURE_NAME = "Log Info"
FEATURE_VERSION = "v3.26.0"

# 這個功能挑選的檔案類型。
SOURCE_SUFFIX = ".log"

# Export JSON 產出的那份檔案的版號。
#
# 與 pps_log_utils.SCHEMA_VERSION 是**兩件事**：那一個是「每一筆的 info
# 長什麼樣」，這一個是「整份匯出檔案長什麼樣」（頂層有哪些鍵、logs 的元素
# 有哪些鍵）。混成一個的話，改了其中一邊，讀檔的人無從判斷另一邊有沒有
# 跟著變。兩個版號都寫進匯出的檔案裡。
#
#   1  首版：tool / source_path / log_count / logs[]，每一筆是
#      file + parsed + found + info（失敗的多一個 error）
EXPORT_SCHEMA_VERSION = 1
