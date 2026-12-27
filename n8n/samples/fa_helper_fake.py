#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""假的 fa_helper，只為了在本機驗 host 模式的轉接（見 host_entry.py）。

那個系統的 fa_helper 不在這台機器上，但 host 模式只靠「fa_helper 匯入得到」
判斷，所以放一份同名的假貨就能把整條路徑走完一次 —— 不必為了試一行改動上傳。

用法：複製到一個空資料夾，**改名成 fa_helper.py**，旁邊放打包好的 add_analysis_note.py
和 script_utils，然後不給參數跑：

    mkdir /tmp/try && cd /tmp/try
    cp .../n8n/add_analysis_note/add_analysis_note.py .
    cp .../n8n/samples/fa_helper_fake.py ./fa_helper.py
    cp .../n8n/add_analysis_note/samples/sample_pass.log .
    ln -s .../scripts/script_utils .
    python add_analysis_note.py            # 沒有參數，和那個系統一樣

訊息會印成 `FA-LOG | …`、結果會印成 `FA-EMIT | …` 並寫進 emitted.txt，所以
一眼看得出哪些走 log、哪一段走 emit。

**不要把它留在那個系統的 import 路徑上。** 名字一樣，真的那一份會被它蓋掉，
而症狀是「跑得很順但結果沒有送出去」。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# 要分析的 log。預設是同一個資料夾裡的 sample_pass.log。
LOG_NAME = "sample_pass.log"

# emit 收到的東西也寫成一個檔，方便 diff。
EMIT_NAME = "emitted.txt"

emitted = []            # emit() 收到的每一段，給驅動腳本檢查用


def payload():
    """那個系統的任務資料。這裡只放這份測試用得到的兩個鍵。"""
    return {"issue": "FA-1234", "log": os.path.join(HERE, LOG_NAME)}


def issue_key(p):
    return p["issue"]


def log_file():
    return payload()["log"]


def log(message):
    """只有一種等級，一個字串 —— 和那個系統一樣。"""
    sys.stderr.write("FA-LOG | %s\n" % message)


def emit(data):
    """結果通道。"""
    emitted.append(data)
    sys.stderr.write("FA-EMIT | %d 字\n" % len(data))
    with open(os.path.join(HERE, EMIT_NAME), "w", encoding="utf-8") as handle:
        handle.write(data)
