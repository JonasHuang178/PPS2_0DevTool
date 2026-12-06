#!/usr/bin/env python3
"""PPS log 檔案的讀取與解析。

這個模組認得**這個工具約定的 log 版面**：段落標頭加上「鍵 : 值」。它不屬於
任何一個功能 —— 任何需要從 PPS log 取值的腳本、CI、或別的 Python 呼叫端都
可以用：

    from script_utils import pps_log_utils

    info, found = pps_log_utils.parse_file(path)
    print(info["device"]["name"])

命名刻意不是 `log_utils` —— 這個模組**讀** log 檔案，而 `logger` 是**寫**診斷
輸出的地方。兩個名字只差一個字而做的是相反的事，遲早有人 import 錯一個，而
症狀（「怎麼沒有這個函式」）看不出成因。

遵守共用模組的四條規則（見 AUTHORING 3.8）：不印 stdout、不結束行程、
不讀設定檔或環境變數、回傳資料結構而不是 JSON 字串。錯誤以**可區分的例外
型別**拋出，入口腳本才能依型別給出不同的訊息。
"""

import os
import re

from script_utils import logger

__all__ = ["SCHEMA_VERSION", "SECTIONS", "FIELD_PATHS",
           "PpsLogError", "PpsLogNotFound",
           "empty_info", "parse_text", "parse_file"]

# 解析結果的結構版號。欄位增刪或改名時累加。
#
# 回傳的 info 形狀是所有呼叫端共同依賴的契約，而「形狀改了」從欄位值上看不
# 出來 —— 呼叫端只會看到某個欄位永遠是空的。
SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# 格式定義
# ---------------------------------------------------------------------------
#
# 這張表是**唯一**描述 log 版面的地方。換成另一份版面時改這裡，底下的解析
# 程式碼不動，呼叫端也不動。
#
# 形狀：log 的段落名稱 → (結果中的群組鍵, {log 的鍵: 結果中的欄位鍵})
#
# 段落名稱與鍵名的比對都不分大小寫、忽略前後與中間多餘的空白。
#
# ⚠ 目前這份版面是**暫定**的：它是為了讓畫面先跑起來而設計的，不是哪一支
#   真實工具的輸出。確認真實格式之後，改這張表即可；若真實格式不是「段落 +
#   鍵 : 值」（例如 JSON、XML、或值散在執行紀錄中間），那就要換掉底下的
#   parse_text()，但 parse_file() / parse_text() 的介面與 info 的形狀不變。
SECTIONS = {
    "pattern info": ("pattern", {
        "author":  "author",
        "version": "version",
    }),
    "log info": ("log", {
        "execute time": "execute_time",
        "result":       "result",
    }),
    "device info": ("device", {
        "device name":   "name",
        "capacity":      "capacity",
        "version":       "version",
        "model number":  "model_number",
        "serial number": "serial_number",
        "chip id":       "chip_id",
    }),
    "git info - pattern": ("git_pattern", {
        "name":   "name",
        "branch": "branch",
        "sha":    "sha",
    }),
    "git info - common lib c": ("git_common_lib_c", {
        "name":   "name",
        "branch": "branch",
        "sha":    "sha",
    }),
    "git info - common lib cpp": ("git_common_lib_cpp", {
        "name":   "name",
        "branch": "branch",
        "sha":    "sha",
    }),
}


def FIELD_PATHS():
    """回傳結果結構中所有欄位的 (群組鍵, 欄位鍵)，供呼叫端逐欄走訪。

    寫成函式而不是常數：它完全由 SECTIONS 推導出來，兩份各自維護的話，
    改了 SECTIONS 卻漏改另一份的症狀是「某一欄永遠不會被處理」。
    """
    paths = []
    for group, fields in SECTIONS.values():
        for field in fields.values():
            paths.append((group, field))
    return paths


# ---------------------------------------------------------------------------
# 例外
# ---------------------------------------------------------------------------

class PpsLogError(Exception):
    """這個模組拋出的所有錯誤的基底。"""


class PpsLogNotFound(PpsLogError):
    """指定的 log 檔案不存在或不是一個檔案。"""


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------

# 段落標頭：整行只有 [ ... ]。
_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")

# 鍵值行：鍵 : 值。值可以是空的，也可以含冒號（只切第一個）。
_FIELD_RE = re.compile(r"^\s*([^:]+?)\s*:\s*(.*?)\s*$")


def _normalize(text):
    """比對用的正規化：轉小寫、前後去空白、中間連續空白壓成一個。

    log 的欄位是對齊過的，`Device Name    :` 與 `Device Name :` 是同一個鍵。
    """
    return re.sub(r"\s+", " ", text.strip().lower())


def empty_info():
    """回傳所有欄位都是空字串的結果結構。

    解析結果一律是**完整**的結構，缺的欄位是空字串而不是鍵不存在 ——
    呼叫端因此不需要為每一個欄位寫「有沒有這個鍵」的判斷，而漏寫那個判斷
    的症狀（KeyError，或畫面上顯示 undefined）只會在剛好缺那一欄的 log 上
    出現，不會在測試用的那幾份上出現。
    """
    info = {}
    for group, fields in SECTIONS.values():
        info[group] = dict((key, "") for key in fields.values())
    return info


def parse_text(text):
    """解析 log 的內容，回傳 (結果結構, 找到的欄位數)。

    規則刻意寬鬆，因為 log 是別的程式產生的，格式隨時會多一段少一段：

    - 不認得的段落與鍵**略過**，不是錯誤
    - 認得的段落裡缺的鍵留空字串
    - 段落名稱與鍵名比對時不分大小寫、忽略前後與中間多餘的空白
    - 同一個鍵出現多次時**後者覆蓋前者**（log 通常是追加寫入的，
      後面那一次才是這一輪的值）
    - 段落外的鍵值行一律略過 —— 執行紀錄那幾百行裡的 `[14:32:07.118]`
      不會被當成段落，`Total elapsed 00:00:12.399` 也不會被當成欄位

    「找到的欄位數」讓呼叫端分得出「這份 log 沒有這些欄位」與「這份 log
    有欄位但都是空的」—— 兩者的結果結構長得一模一樣。
    """
    info = empty_info()
    found = 0

    group = None
    fields = None

    for line in text.splitlines():
        section = _SECTION_RE.match(line)
        if section:
            name = _normalize(section.group(1))
            if name in SECTIONS:
                group, fields = SECTIONS[name]
            else:
                # 不認得的段落：離開目前段落，裡面的鍵值行不會被誤收。
                group, fields = None, None
            continue

        if group is None:
            continue

        field = _FIELD_RE.match(line)
        if not field:
            continue

        key = _normalize(field.group(1))
        if key not in fields:
            continue

        info[group][fields[key]] = field.group(2)
        found += 1

    return info, found


def parse_file(path):
    """讀取並解析一份 log，回傳 (結果結構, 找到的欄位數)。

    檔案不存在時拋出 PpsLogNotFound —— 共用模組不呼叫 sys.exit()，
    當函式庫用時那會把整個行程拖走（AUTHORING 3.8 第 2 條）。

    以 utf-8 讀取，無法解碼的位元組以替代字元取代而不是中止：log 常混進
    裝置吐出來的原始位元組，為了那幾個位元組讓整份 log 讀不到，使用者看到
    的會是「這份 log 壞了」，而他要的那幾個欄位其實好端端地在前三十行。
    """
    if not os.path.isfile(path):
        raise PpsLogNotFound("檔案不存在：%s" % path)

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    info, found = parse_text(text)
    logger.debug("解析 %s：找到 %d 個欄位", path, found)
    return info, found
