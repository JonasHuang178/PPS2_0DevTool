#!/usr/bin/env python3
"""Log Info 的功能專屬定義。

只有「這個功能自己的東西」放在這裡 —— 通用能力（掃描目錄、檔案讀寫）都在
script_utils/ 之下，任何功能都能用。
"""

__all__ = ["FEATURE_NAME", "FEATURE_VERSION", "SOURCE_SUFFIX"]

# 這個功能的名稱與版號。入口腳本共用這一份。
#
# 版號規則見 docs/contributing.md 的「版號」一節 —— 那裡是唯一的來源，這裡只放值。
#
# 這個功能的畫面產出不會脫離產生它的環境，所以版號沒有一份報告可以承載 ——
# 入口腳本因此在開始時把它記進診斷輸出，那是唯一看得到它的地方。
FEATURE_NAME = "Log Info"
FEATURE_VERSION = "v2.0.0"

# 這個功能挑選的檔案類型。
SOURCE_SUFFIX = ".log"
