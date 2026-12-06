#!/usr/bin/env python3
"""Log Info 的功能專屬定義與 log 解析。

只有「這個功能自己的東西」放在這裡 —— 通用能力（掃描目錄、整檔讀取）都在
script_utils/ 之下，任何功能都能用。

log 的版面長什麼樣、哪一個段落的哪一個鍵對應畫面上的哪一個欄位，是這個功能
獨有的契約，所以寫在這裡而不是 script_utils/：第二個功能不會需要它。

解析寫在套件裡、不寫在入口腳本裡，是為了讓別的呼叫端（CI、別的 Python）能
`from log_info import parse_log` 直接用，不必開子行程。
"""

import os
import re

__all__ = ["FEATURE_NAME", "FEATURE_VERSION", "SOURCE_SUFFIX",
           "LOG_SCHEMA_VERSION", "SECTION_FIELDS", "empty_info",
           "parse_log", "parse_text"]

# 這個功能的名稱與版號。入口腳本共用這一份。
#
# 版號規則見 docs/contributing.md 的「版號」一節 —— 那裡是唯一的來源，這裡只放值。
#
# 這個功能的畫面產出不會脫離產生它的環境，所以版號沒有一份報告可以承載 ——
# 入口腳本因此在開始時把它記進診斷輸出，那是唯一看得到它的地方。
FEATURE_NAME = "Log Info"
FEATURE_VERSION = "v2.1.0"

# 這個功能挑選的檔案類型。
SOURCE_SUFFIX = ".log"

# 解析結果的結構版號。欄位增刪或改名時累加。
#
# 回應的 data 形狀是 Qt 端與任何其他呼叫端共同依賴的契約，而「形狀改了」
# 從欄位值上看不出來 —— 呼叫端只會看到某個欄位永遠是空的。
LOG_SCHEMA_VERSION = 1

# log 的段落與欄位 → 回應中的鍵。
#
# 這張表是**唯一**描述 log 版面的地方：換成另一種 log 格式時改這裡，
# 解析的程式碼不動。段落名稱與鍵名的比對都不分大小寫、忽略前後空白。
#
# 形狀：段落名稱 → (回應中的群組鍵, {log 的鍵: 回應中的欄位鍵})
SECTION_FIELDS = {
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

# 段落標頭：整行只有 [ ... ]。
_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")

# 鍵值行：鍵 : 值。值可以是空的，也可以含冒號（只切第一個）。
_FIELD_RE = re.compile(r"^\s*([^:]+?)\s*:\s*(.*?)\s*$")


def empty_info():
    """回傳所有欄位都是空字串的結果結構。

    解析結果一律是**完整**的結構，缺的欄位是空字串而不是鍵不存在 ——
    呼叫端因此不需要為每一個欄位寫「有沒有這個鍵」的判斷，而漏寫那個判斷
    的症狀（KeyError 或顯示 undefined）只會在剛好缺那一欄的 log 上出現。
    """
    info = {}
    for group, fields in SECTION_FIELDS.values():
        info[group] = dict((key, "") for key in fields.values())
    return info


def parse_text(text):
    """解析 log 的內容，回傳 (結果結構, 找到的欄位數)。

    規則刻意寬鬆，因為 log 是別的程式產生的，格式隨時會多一段少一段：

    - 不認得的段落與鍵**略過**，不是錯誤
    - 認得的段落裡缺的鍵留空字串
    - 段落名稱與鍵名比對時不分大小寫、忽略前後空白與欄位對齊用的空白
    - 同一個鍵出現多次時**後者覆蓋前者**（log 通常是追加寫入的，
      後面那一次才是這一輪的值）
    - 段落外的鍵值行一律略過 —— 執行紀錄那幾百行裡的 `[14:32:07.118]`
      不會被當成段落，`Total elapsed 00:00:12.399` 也不會被當成欄位
    """
    info = empty_info()
    found = 0

    group = None
    fields = None

    for line in text.splitlines():
        section = _SECTION_RE.match(line)
        if section:
            name = section.group(1).strip().lower()
            # 把欄位對齊用的連續空白壓成一個，"Git Info -  Pattern" 照樣認得。
            name = re.sub(r"\s+", " ", name)
            if name in SECTION_FIELDS:
                group, fields = SECTION_FIELDS[name]
            else:
                # 不認得的段落：離開目前段落，裡面的鍵值行不會被誤收。
                group, fields = None, None
            continue

        if group is None:
            continue

        field = _FIELD_RE.match(line)
        if not field:
            continue

        key = re.sub(r"\s+", " ", field.group(1).strip().lower())
        if key not in fields:
            continue

        info[group][fields[key]] = field.group(2)
        found += 1

    return info, found


def parse_log(path):
    """讀取並解析一份 log，回傳 (結果結構, 找到的欄位數)。

    讀不到檔案時拋出 ValueError —— 入口腳本負責把它變成一則 FAIL，
    套件本身不呼叫 sys.exit()（當函式庫用時那會把整個行程拖走）。

    以 utf-8 讀取，無法解碼的位元組以替代字元取代而不是中止：log 常混進
    裝置吐出來的原始位元組，為了那幾個位元組讓整份 log 讀不到，使用者看到
    的會是「這份 log 壞了」，而他要的那幾個欄位其實好端端地在前三十行。
    """
    if not os.path.isfile(path):
        raise ValueError("檔案不存在：%s" % path)

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return parse_text(handle.read())
