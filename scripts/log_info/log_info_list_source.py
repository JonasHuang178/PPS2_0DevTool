#!/usr/bin/env python3
"""Log Info —— 取得來源清單。

列出來源路徑底下**整棵樹**的 .log 檔案，供使用者在畫面上挑選。

    python log_info_list_source.py --help
    python log_info_list_source.py --dump-config > run.json
    python log_info_list_source.py --request run.json
"""

import os
import re
import sys

# 入口腳本放在 scripts/<功能>/ 底下，而 Python 只把「腳本所在目錄」放進
# sys.path —— 少了下面這一行，命令列直接執行時 script_io 與 script_utils
# 都匯不到。Qt 會注入指向 scripts/ 的 PYTHONPATH，但那不能當成前提：
# 命令列與 CI 直接執行時沒有那個環境，而那是本專案明確支援的用法。
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import script_io
import log_info
from script_utils import logger
from script_utils import system_utils

REQUEST_VERSION = "2.0.0"
ACTION          = "list_source"
DESCRIPTION     = "列出來源路徑該層的 .log 檔案"


def _natural_key(name):
    """自然排序用的鍵：數字段落依數值比較，其餘不分大小寫。

    log 檔名幾乎都帶編號，純字典序會把 run10.log 排在 run2.log 之前，
    使用者只會覺得清單沒排序。不分大小寫則是因為 ASCII 序會把所有大寫排在
    所有小寫之前，症狀一樣。

    數字段落回傳 (0, 數值)、文字段落回傳 (1, 字串)，兩種 tuple 之間才不會
    在 Python 3 相互比較而拋 TypeError。

    （Single Building 在 Qt 端做同一件事，兩邊各自實作：它排的是兩個清單之間
    搬動的項目，本功能排的是腳本的產出。共用要先決定共用層放哪裡，而目前
    只有這兩處。）
    """
    parts = re.split(r"(\d+)", name.lower())
    return [(0, int(part)) if part.isdigit() else (1, part) for part in parts]


def _display_name(path, base):
    """清單上顯示的名稱：相對於 base 的路徑；不在 base 底下時用檔名。

    不在底下的情況理論上不會發生（這些路徑就是從 base 走出來的），但
    relpath 在 Windows 跨磁碟機會拋例外，而為了一個理論上的狀況讓整個清單
    取不到並不划算。
    """
    try:
        relative = os.path.relpath(path, base)
    except ValueError:
        return os.path.basename(path)
    if relative.startswith(os.pardir):
        return os.path.basename(path)
    return relative


# 檔名最後一段若是這個，代表那一輪是失敗的。
#
#     PPS2_E27T_RDT_20261213_FAIL.log  ->  失敗
#     PPS2_E27T_RDT_20261213_PASS.log  ->  不是
#
# 判在這裡而不是 Qt 端：「檔名長這樣代表失敗」是一條會改的規則（命名慣例是
# 人訂的），而規則一律留在 Python。Qt 只拿到一個布林，負責把那一列畫成紅色。
#
# 不分大小寫：命名慣例沒有強制大小寫，而 `fail` 與 `FAIL` 是同一件事。
FAILED_SUFFIX = "FAIL"


def _failed_by_name(path):
    """檔名去掉副檔名之後，用 `_` 切開的最後一段是不是 FAIL。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem.rsplit("_", 1)[-1].strip().upper() == FAILED_SUFFIX


def main():
    req = script_io.parse_request(
        action=ACTION,
        description=DESCRIPTION,
        request_version=REQUEST_VERSION,

        # 這支腳本不需要任何自訂設定鍵，也不需要參數 ——
        # 要掃哪裡完全由請求 JSON 的 source_path 決定。
        config=[],
        params=[],
    )

    # 版號記進診斷：這個功能的產出不會脫離產生它的環境，所以沒有一份報告
    # 可以承載版號 —— console 是唯一看得到它的地方（見 log_info 套件）。
    logger.info("%s %s", log_info.FEATURE_NAME, log_info.FEATURE_VERSION)

    source_path = req["source_path"]
    if not source_path:
        # Qt 端在來源路徑為空時根本不會呼叫這支腳本，但命令列使用者會。
        script_io.reply_fail("未指定來源路徑", code="SOURCE_PATH_EMPTY")

    logger.info("掃描來源路徑：%s", source_path)
    script_io.progress("掃描來源路徑…")

    # 遞迴：log 常常一輪一個資料夾（依機台、依日期分），只掃最上面那一層
    # 的話，使用者把路徑指到「全部 log 的根目錄」會看到一個空清單，而那個
    # 目錄裡明明有幾百份 log。
    files = system_utils.list_files_by_suffix(source_path,
                                              log_info.SOURCE_SUFFIX,
                                              recursive=True)

    # 顯示名稱改成**相對於來源路徑**的寫法。
    #
    # 遞迴之後同名檔案是常態（每個資料夾裡都有一份 run.log），清單上只顯示
    # 檔名的話，畫面上會出現好幾列一模一樣的字，而使用者無從分辨。相對路徑
    # 同時把「這一份在哪個子資料夾」說清楚，那往往就是他要找的依據。
    #
    # 不遞迴時這個值就等於檔名本身，所以這一段對單層目錄沒有任何影響。
    for item in files:
        item["name"] = _display_name(item["path"], source_path)

        # 失敗與否從**檔名**看，不開檔 —— 這一步只是列清單，而開一百份 log
        # 只為了決定清單的顏色，會讓切換來源路徑從瞬間變成等好幾秒。真正的
        # 判定在右側欄位（那一份選到時才解析）。
        item["failed"] = _failed_by_name(item["path"])

    # 排序在這裡做，不在 Qt 端。
    #
    # 「使用者看到的順序」是這一步的產出的一部分，而產出是腳本的責任 ——
    # 命令列與 CI 拿到的清單因此與畫面上看到的同一個順序。
    # 排序的鍵是相對路徑，所以同一個子資料夾的檔案會排在一起。
    files.sort(key=lambda item: _natural_key(item["name"]))

    logger.info("找到 %d 個 %s（含子目錄）", len(files), log_info.SOURCE_SUFFIX)

    # 找到 0 個是成功而非失敗 ——「這個目錄沒有 log」不是錯誤，
    # 回 FAIL 會讓使用者每次選到空目錄都看到一個錯誤訊息框。
    script_io.reply(
        message="找到 %d 個 %s 檔案" % (len(files), log_info.SOURCE_SUFFIX),
        detail="來源路徑：%s" % source_path,
        data={"files": files},
    )


if __name__ == "__main__":
    script_io.run(main)
