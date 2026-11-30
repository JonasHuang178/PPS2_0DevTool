#!/usr/bin/env python3
"""log_analyze.py 的加強版：把能用程式決定的事，從 AI 手上拿回來。

和 tools/log_analyze.py 的差別只有兩件事（輸出的 JSON 形狀完全一樣）：

  第 1 招 —— 值必須出自 log
      AI 回的 value 必須真的出現在 log 裡，evidence 必須是 log 的完整一行。
      憑空捏的值（log 寫 debug mode 卻回 normal mode）當場被擋下、觸發重問。

  第 2 招 —— 照抄的欄位改由程式查表填
      AI 只回 case_id 與 evidence 兩個鍵，case_name / root_cause / action
      由程式從 CASES 查表填進去，所以那三欄逐字等於 CASES 裡寫的原文，
      不可能被 AI 改寫。case_id 不是已定義的編號就擋下、觸發重問。
      extracts 的 item 同理：必須是 EXTRACTS 裡定義過的項目名稱。

CASES 與 EXTRACTS 還是同一份自然語言文字 —— 程式只是自己也讀一遍，
把案例表與項目名稱清單解析出來當查表與驗證的依據。規則的寫法完全沒變。

沒有實作的：第 3 招（允許值清單）、第 4 招（text 由程式組）。
text 仍由 AI 組，所以它是這份輸出裡唯一還有自由度的欄位。

    pip install requests
    python tools/log_analyze_strict.py
    python tools/log_analyze_strict.py > result.json      # stdout 只有 JSON
"""

import json
import os
import sys

# ===========================================================================
# 設定區：以下都寫死，請改成你自己的值
# （跟 tools/ai_prompt_demo.py 同名，把你那邊已經可以跑的兩行直接複製過來）
# ===========================================================================

AI_CONNECTION = "openai:https://ai.example.com/api/external/v1/chat:PUT_YOUR_SHARE_CODE_HERE"
AI_API_KEY = "PUT_YOUR_API_KEY_HERE"
AI_VERIFY_SSL = False
AI_TIMEOUT_SECONDS = 120
AI_RETRIES = 1

# 要分析的 log 檔名，固定找這支 py 的同一個資料夾。
LOG_FILENAME = "test.log"

# AI 回的內容不符（格式錯、值不在 log 裡、case_id 不存在）時重問幾次。
AI_REASK = 1

# 關鍵訊息沒找到時，要不要輸出一筆標示。False 就叫 AI 安靜略過那一條。
REPORT_MISSING = True

# 物件出現清單外的鍵時，要不要當成格式錯誤。
STRICT_KEYS = True

# --- 第 1 招的三道檢查，各自可以單獨關掉 -----------------------------------

# value 必須出現在 log 裡（空字串＝沒命中，豁免）。
CHECK_VALUE_IN_LOG = True

# evidence 必須是 log 的完整一行（空字串豁免）。
CHECK_EVIDENCE_IS_LINE = True

# 比對時把連續空白視為一個空白。log 裡 "debug  mode" 打了兩個空白、AI 回
# "debug mode" 這種情形不該算幻覺，所以預設開著。要逐字元嚴格比對就設 False。
COLLAPSE_WHITESPACE_WHEN_CHECKING = True

# --- 第 2 招的兩道檢查 -----------------------------------------------------

# item 必須是 EXTRACTS 裡定義過的項目名稱。
CHECK_ITEM_NAME = True

# case_id 必須是 CASES 裡定義過的編號（或 UNKNOWN）。這一招的核心，
# 關掉的話 case_name / root_cause / action 就沒東西可查，所以不給關。

# ===========================================================================
# 輸出的欄位定義
#
# 注意這裡有兩組 verdict 欄位：
#   AI_VERDICT_SCHEMA  —— 要 AI 回的，只有 case_id 與 evidence
#   VERDICT_KEYS       —— 最終輸出的五個鍵，中間三個由程式查表補上
# extracts 沒有這個分別，三個鍵都還是 AI 回的（text 要到第 4 招才收回來）。
# ===========================================================================

EXTRACT_SCHEMA = [
    ("item", "項目名稱", "這一筆是哪一條關鍵訊息，照抄該條規則的「項目名稱」，必須是清單裡定義過的名稱"),
    ("value", "取到的值", "從 log 裡取到的原文，必須真的出現在 log 裡；該條一次都沒命中時給空字串"),
    ("text", "輸出句子", "照該條規則的「輸出條件」或「輸出」欄位組出來的句子"),
]

AI_VERDICT_SCHEMA = [
    ("case_id", "案例編號", "命中的案例編號，例如 CASE-001，必須是案例清單裡定義過的編號；判不出來時給 UNKNOWN"),
    ("evidence", "判定依據", "支撐這一筆的那一行 log 原文，必須是 log 裡的完整一行，不要拼接、不要改字"),
]

EXTRACT_KEYS = [key for key, _label, _note in EXTRACT_SCHEMA]
AI_VERDICT_KEYS = [key for key, _label, _note in AI_VERDICT_SCHEMA]

# 最終輸出的 verdict 五個鍵。中間三個的值由 _fill_case() 從案例表填入。
VERDICT_KEYS = ["case_id", "case_name", "root_cause", "action", "evidence"]

# ===========================================================================
# 關鍵訊息規則。寫法和 log_analyze.py 完全一樣，見該檔或 log_analyze_spec.md。
#
#   項目名稱 / 怎麼找 / 要取什麼 / 多筆處理 / 輸出條件（選填）/ 輸出
#
# 「項目名稱」這一欄現在還多一個用途：程式會把它解析出來，當成 item 的
# 合法值清單（第 2 招）。所以同一份 EXTRACTS 裡不要有重複的項目名稱。
#
# 「輸出條件」的順序照「資料不存在 → 存在且符合 → 存在但不符合」排。因為負面
# 條件（「值不包含 X」）在 value 是空字串時也成立，「沒命中」排到後面就會被它
# 搶走，講出過度斷定的話。這一支是第一個成立的就停，順序直接決定結果。
# ===========================================================================

EXTRACTS = """
[關鍵訊息 K-001]
項目名稱：測試模式
怎麼找：在 log 裡找出現 "support mode:" 的那一行。
要取什麼：取 "support mode:" 這個冒號後面的全部內容，到該行結尾為止。冒號後面可能有一個以上的空白，要全部去掉；取到的內容前後空白也要去掉。例如 "support mode:  debug mode" 要取到的是 debug mode，不是 "  debug mode" 也不是整行。
多筆處理：只取第一個。
輸出條件：
- 如果這一條一次都沒命中，輸出：log 裡沒有記錄測試模式
- 如果 log 裡有出現 "Test Case Fail"，而且取到的值包含 "debug mode"，輸出：本次測試為 Fail，並開啟 debug mode
- 如果 log 裡有出現 "Test Case Fail"，而且取到的值不包含 "debug mode"，輸出：本次測試為 Fail，沒有開啟 debug mode
輸出：此測試模式為 `<取到的內容>`

[關鍵訊息 K-002]
項目名稱：測試項目
怎麼找：在 log 裡找出現 "suite=" 的那一行。
要取什麼：取 "suite=" 後面緊接著的那一個字，遇到空白、逗號或行尾就停。例如 "TestRunner start, suite=PPS2_Basic, device=COM5" 要取到的是 PPS2_Basic，不要把後面的逗號或 device=COM5 一起取進來。
多筆處理：只取第一個。
輸出：此測試項目為 `<取到的內容>`

[關鍵訊息 K-003]
項目名稱：連接裝置
怎麼找：在 log 裡找出現 "Device connected:" 的那些行。
要取什麼：取 "Device connected:" 冒號後面的第一個字，遇到空白或括號就停。例如 "Device connected: COM5 (baud 115200)" 要取到的是 COM5，不要把括號那段一起取進來。
多筆處理：全部列出。log 裡有幾行就輸出幾筆，依出現順序。
輸出：此次連接的裝置為 `<取到的內容>`

[關鍵訊息 K-004]
項目名稱：失敗的測項
怎麼找：在 log 裡找出現 "Test Case Fail:" 的那些行。
要取什麼：取 "Test Case Fail:" 冒號後面的測項名稱，遇到空白或左括號就停。例如 "Test Case Fail: Flash_Write_Verify (expected 0xA5, actual 0x00)" 要取到的是 Flash_Write_Verify，不要把括號裡的預期值與實際值一起取進來。
多筆處理：全部列出。log 裡有幾行就輸出幾筆，依出現順序。
輸出：失敗的測項為 `<取到的內容>`

[關鍵訊息 K-005]
項目名稱：測試結果統計
怎麼找：在 log 裡找出現 "TestRunner finished:" 的那一行。
要取什麼：取 "TestRunner finished:" 冒號後面的全部內容，到該行結尾為止，前後空白去掉。例如 "TestRunner finished: 2 passed, 1 failed" 要取到的是 2 passed, 1 failed，這一條的逗號是內容的一部分，要保留。
多筆處理：只取第一個。
輸出：此次測試結果為 `<取到的內容>`
"""

# ===========================================================================
# 案例說明。寫法和 log_analyze.py 完全一樣，但現在它同時是**程式的查表來源**：
# 「案例名稱」、「根本原因」、「處理方式」三欄會被解析進 CASE_TABLE，
# 最終輸出直接用這裡的原文，AI 不經手（第 2 招）。
#
# 所以這三欄的文字就是你的輸出內容，改這裡等於改輸出。
# 「判定條件」只給 AI 判斷用，不會出現在輸出裡。
# ===========================================================================

CASES = """
[案例 CASE-001]
案例名稱：測試案例失敗
判定條件：log 裡出現 "Test Case Fail" 這個字串。
根本原因：測試項目的實際結果與預期值不符，待測程式或測項條件其中一方有問題。
處理方式：比對該測項的預期值與實際值，先確認測項條件是否仍符合現行規格，再回報給該測項的負責人。

[案例 CASE-002]
案例名稱：裝置未連接
判定條件：log 裡出現 "Device not found"、"No device" 或 "device disconnected" 之類找不到裝置或裝置中途斷線的訊息。
根本原因：測試開始前裝置沒有被正確連上，或中途斷線。
處理方式：檢查傳輸線與電源，重新插拔裝置並確認在裝置管理員中出現後再重跑一次。

[案例 CASE-003]
案例名稱：連線逾時
判定條件：log 裡出現 "Timeout"、"timed out" 或 "connection refused" 之類連線失敗的訊息。
根本原因：與目標服務或裝置的連線在時限內沒有完成，可能是網路不通或對端沒有回應。
處理方式：確認網路與對端服務是否存活，必要時調高逾時秒數後重試。
"""

# 判不出任何案例時用的那一筆。case_id 固定是 UNKNOWN，其餘由這裡提供
# —— 和已定義的案例一樣，這幾個字也不經過 AI。
UNKNOWN_CASE_ID = "UNKNOWN"
UNKNOWN_CASE = {
    "case_name": "無法判定",
    "root_cause": "無法判定",
    "action": "請人工檢視這份 log",
}

MISSING_RULE_ON = ("如果某一條關鍵訊息在 log 裡一次都沒命中，仍要輸出一筆：item 是該條的項目名稱，value 是空字串，"
                   "text 的決定方式是——該條的「輸出條件」裡有針對「沒命中」的條件成立時用那一句，"
                   "否則用「未找到：該條的項目名稱」。")
MISSING_RULE_OFF = "如果某一條關鍵訊息在 log 裡一次都沒命中，就不要為它輸出任何一筆。"

PROMPT_TEMPLATE = """你是一個 log 分析助手。請對下面這份 log 做兩件事：擷取關鍵訊息、判定所屬案例。

第一件事 —— 擷取關鍵訊息，結果放進 extracts：
「關鍵訊息清單」裡每一條都有「項目名稱」、「怎麼找」、「要取什麼」、「多筆處理」、「輸出」這幾個欄位，有些還有選填的「輸出條件」，請嚴格照著做：
1. 先照「怎麼找」在 log 裡定位。
2. 再照「要取什麼」描述的起點與終點取值 —— 界線以那一條寫的為準，不要自己擴大或縮小範圍。
3. 取到的內容必須是 log 裡**真實存在**的原文，原樣保留大小寫（前後空白去掉），不要翻譯、不要改寫、不要自行補字或補單位。你回的值會被拿去跟 log 原文比對，比不到就算你答錯、會要求你重答。log 裡沒有的內容就不要回，寧可留空字串。
4. 「多筆處理」寫「只取第一個」的，命中幾次都只輸出一筆，取 log 裡第一次出現的那一個；寫「全部列出」的，命中幾次就輸出幾筆，依在 log 裡出現的順序。
5. 句子要用哪一句，照這個順序決定：
   a. 該條有「輸出條件」時，由上而下逐條判斷，第一個成立的就用它的句子，後面的不再看。條件可能是在講取到的值，也可能是在講整份 log 裡有沒有某個字串，兩種都要照字面判斷，不要自己加條件也不要自己放寬。
   b. 所有條件都不成立（或該條沒寫「輸出條件」）時，用「輸出」那一句。
   c. 句子裡用 <取到的內容> 標示的地方換成該筆取到的值，其餘文字（包含反引號）照抄，不要改寫。
6. extracts 的每一筆是一個物件，只有這 {extract_count} 個鍵，不要多也不要少：
{extract_key_doc}
   其中 item 只能是這幾個名稱之一：{item_names}
7. extracts 的排序：照「關鍵訊息清單」的條目順序，同一條的多筆連在一起、依 log 出現順序。
{missing_rule}
不要輸出清單裡沒有的項目，也不要自己推論 log 裡沒寫的事情。

第二件事 —— 判定所屬案例，結果放進 verdict：
1. 只能從「案例清單」裡選，不可以自己發明案例。符合幾個案例就輸出幾筆，不要勉強只挑一個，也不要把不符合的硬湊進來。
2. 同一個案例在 log 裡命中多次時，合併成一筆，evidence 放第一次命中的那一行。
3. verdict 的每一筆是一個物件，**只有這 {ai_verdict_count} 個鍵**，不要多也不要少：
{ai_verdict_key_doc}
   case_id 只能是這幾個編號之一：{case_ids}
4. **不要回案例名稱、根本原因、處理方式。** 那三項由程式自己照案例清單填，你回了也會被忽略，而且會被當成格式錯誤要求重答。你只要選對 case_id。
5. evidence 必須是 log 裡的完整一行，整行照抄（含時間戳），不要只回片段、不要把兩行拼在一起、不要改任何字。同樣會被拿去跟 log 比對。
6. verdict 的排序：照各筆 evidence 在 log 裡出現的先後。
7. 如果沒有任何案例符合，verdict 就只輸出這一筆：{unknown_row}

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵，兩者的值都是物件陣列。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 關鍵訊息清單 ===
{extracts}

=== 案例清單 ===
{cases}

=== 輸出範例（形狀參考，內容請照這份 log 實際填） ===
{example}

=== 要分析的 log ===
{log}
"""

OUTPUT_EXAMPLE = """{
  "extracts": [
    {"item": "測試模式", "value": "debug mode", "text": "（照該條的輸出條件或輸出欄位組出來的句子）"},
    {"item": "連接裝置", "value": "COM7", "text": "此次連接的裝置為 `COM7`"},
    {"item": "連接裝置", "value": "COM8", "text": "此次連接的裝置為 `COM8`"},
    {"item": "失敗的測項", "value": "", "text": "未找到：失敗的測項"}
  ],
  "verdict": [
    {"case_id": "CASE-001", "evidence": "（log 裡的完整一行，整行照抄）"},
    {"case_id": "CASE-003", "evidence": "（log 裡的完整一行，整行照抄）"}
  ]
}"""

# ===========================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))

from script_utils import ai_utils          # noqa: E402  （掛好路徑才 import）


# ---------------------------------------------------------------------------
# 把自然語言的規則區塊解析成程式用得到的表
#
# 解析的是**我們自己的區塊格式**（固定的 "[標頭]" 與 "欄位：值"），不是 log 內容 ——
# log 的判斷一律交給 AI。這裡只是讓程式和 AI 讀同一份文字，案例表不必另外維護
# 一份、也就不會和 CASES 不同步。
# ---------------------------------------------------------------------------

def _parse_blocks(text, header_prefix):
    """把 "[<header_prefix> 某編號]" 開頭的區塊解析成 [(編號, {欄位: 值}), ...]。

    只收「欄位：值」寫在同一行的欄位（案例表要用的四欄都是這種）。像「輸出條件」
    那種條列式的多行欄位不會被收進來，也不需要 —— 它只給 AI 看。
    """
    opener = "[%s " % header_prefix
    blocks = []
    fields = None

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith(opener) and line.endswith("]"):
            ident = line[len(opener):-1].strip()
            fields = {}
            blocks.append((ident, fields))
            continue
        if fields is None or "：" not in line or line.startswith("-"):
            continue
        key, _, value = line.partition("：")
        key = key.strip()
        value = value.strip()
        if key and value:
            fields.setdefault(key, value)

    return blocks


def _build_case_table():
    """從 CASES 解析出 {case_id: {case_name, root_cause, action}}。"""
    table = {}
    for case_id, fields in _parse_blocks(CASES, "案例"):
        missing = [name for name in ("案例名稱", "根本原因", "處理方式")
                   if name not in fields]
        if missing:
            raise ValueError("案例 %s 缺少欄位：%s" % (case_id, "、".join(missing)))
        if case_id in table:
            raise ValueError("案例編號重複：%s" % case_id)
        table[case_id] = {
            "case_name": fields["案例名稱"],
            "root_cause": fields["根本原因"],
            "action": fields["處理方式"],
        }
    if not table:
        raise ValueError("CASES 裡一個案例都沒解析到，檢查區塊格式")
    return table


def _build_item_names():
    """從 EXTRACTS 解析出項目名稱清單，當 item 的合法值。"""
    names = []
    for ident, fields in _parse_blocks(EXTRACTS, "關鍵訊息"):
        name = fields.get("項目名稱")
        if not name:
            raise ValueError("關鍵訊息 %s 沒有「項目名稱」" % ident)
        if name in names:
            raise ValueError("項目名稱重複：%s" % name)
        names.append(name)
    if not names:
        raise ValueError("EXTRACTS 裡一條規則都沒解析到，檢查區塊格式")
    return names


CASE_TABLE = _build_case_table()
ITEM_NAMES = _build_item_names()


# ---------------------------------------------------------------------------
# prompt
# ---------------------------------------------------------------------------

def _key_doc(schema):
    """把欄位定義攤成 prompt 裡那段鍵名說明。"""
    return "\n".join(
        '   - "%s"（%s）：%s' % (key, label, note)
        for key, label, note in schema
    )


def build_prompt(log_text):
    """把關鍵訊息清單、案例清單、形狀範例與 log 全文組成一個 prompt。"""
    unknown_row = {"case_id": UNKNOWN_CASE_ID, "evidence": ""}
    return PROMPT_TEMPLATE.format(
        extract_count=len(EXTRACT_SCHEMA),
        extract_key_doc=_key_doc(EXTRACT_SCHEMA),
        item_names="、".join(ITEM_NAMES),
        ai_verdict_count=len(AI_VERDICT_SCHEMA),
        ai_verdict_key_doc=_key_doc(AI_VERDICT_SCHEMA),
        case_ids="、".join(sorted(CASE_TABLE) + [UNKNOWN_CASE_ID]),
        missing_rule=MISSING_RULE_ON if REPORT_MISSING else MISSING_RULE_OFF,
        unknown_row=json.dumps(unknown_row, ensure_ascii=False),
        extracts=EXTRACTS.strip(),
        cases=CASES.strip(),
        example=OUTPUT_EXAMPLE,
        log=log_text.strip(),
    )


# ---------------------------------------------------------------------------
# 形狀檢查（和 log_analyze.py 相同）
# ---------------------------------------------------------------------------

def _check_objects(rows, keys, key):
    """檢查某一段是不是「每筆都是帶指定鍵、值都是字串」的物件陣列。"""
    if not isinstance(rows, list):
        raise ValueError("%s 不是陣列，而是 %s" % (key, type(rows).__name__))
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("%s 第 %d 筆不是物件，而是 %s"
                             % (key, index + 1, type(row).__name__))
        missing = [name for name in keys if name not in row]
        if missing:
            raise ValueError("%s 第 %d 筆缺少鍵：%s"
                             % (key, index + 1, "、".join(missing)))
        if STRICT_KEYS:
            extra = [name for name in row if name not in keys]
            if extra:
                raise ValueError("%s 第 %d 筆有多餘的鍵：%s"
                                 % (key, index + 1, "、".join(extra)))
        for name in keys:
            if not isinstance(row[name], str):
                raise ValueError("%s 第 %d 筆的 %s 不是字串，而是 %s"
                                 % (key, index + 1, name,
                                    type(row[name]).__name__))


# ---------------------------------------------------------------------------
# 第 1 招：值必須出自 log
# ---------------------------------------------------------------------------

def _collapse(text):
    """把連續空白壓成一個空白，順便去頭尾。"""
    return " ".join(text.split())


def _in_log(value, log_text):
    """value 是不是 log 的子字串。"""
    if value in log_text:
        return True
    if COLLAPSE_WHITESPACE_WHEN_CHECKING:
        return _collapse(value) in _collapse(log_text)
    return False


def _is_log_line(value, log_lines):
    """value 是不是 log 的完整一行。"""
    if value.strip() in log_lines:
        return True
    if COLLAPSE_WHITESPACE_WHEN_CHECKING:
        collapsed = _collapse(value)
        return any(_collapse(line) == collapsed for line in log_lines)
    return False


def _check_values_come_from_log(data, log_text):
    """擋下 AI 憑空捏的值。空字串＝沒命中或 UNKNOWN，一律豁免。"""
    log_lines = [line.strip() for line in log_text.splitlines() if line.strip()]

    if CHECK_VALUE_IN_LOG:
        for index, row in enumerate(data["extracts"]):
            value = row["value"]
            if value and not _in_log(value, log_text):
                raise ValueError(
                    "extracts 第 %d 筆（%s）的 value「%s」在 log 裡找不到，"
                    "不要回 log 裡沒有的內容"
                    % (index + 1, row["item"], value))

    if CHECK_EVIDENCE_IS_LINE:
        for index, row in enumerate(data["verdict"]):
            evidence = row["evidence"]
            if evidence and not _is_log_line(evidence, log_lines):
                raise ValueError(
                    "verdict 第 %d 筆（%s）的 evidence 不是 log 裡的完整一行："
                    "「%s」" % (index + 1, row["case_id"], evidence[:60]))


# ---------------------------------------------------------------------------
# 第 2 招：照抄的欄位改由程式查表填
# ---------------------------------------------------------------------------

def _check_names_are_defined(data):
    """item 與 case_id 必須是我們定義過的值。"""
    if CHECK_ITEM_NAME:
        for index, row in enumerate(data["extracts"]):
            if row["item"] not in ITEM_NAMES:
                raise ValueError(
                    "extracts 第 %d 筆的 item「%s」不是已定義的項目名稱，"
                    "只能是：%s" % (index + 1, row["item"], "、".join(ITEM_NAMES)))

    for index, row in enumerate(data["verdict"]):
        case_id = row["case_id"]
        if case_id != UNKNOWN_CASE_ID and case_id not in CASE_TABLE:
            raise ValueError(
                "verdict 第 %d 筆的 case_id「%s」不是已定義的案例編號，"
                "只能是：%s" % (index + 1, case_id,
                               "、".join(sorted(CASE_TABLE) + [UNKNOWN_CASE_ID])))


def _fill_case(row):
    """把 AI 回的 {case_id, evidence} 補成最終輸出的五個鍵。

    case_name / root_cause / action 的文字全部來自 CASE_TABLE（＝CASES 的原文），
    AI 不經手，所以不可能被改寫。
    """
    case_id = row["case_id"]
    source = UNKNOWN_CASE if case_id == UNKNOWN_CASE_ID else CASE_TABLE[case_id]
    return {
        "case_id": case_id,
        "case_name": source["case_name"],
        "root_cause": source["root_cause"],
        "action": source["action"],
        "evidence": row["evidence"],
    }


# ---------------------------------------------------------------------------
# 串成一個 parse
# ---------------------------------------------------------------------------

def make_parser(log_text):
    """回一支 parse 給 ask() 用。包成閉包是因為檢查需要 log 原文。

    所有檢查都必須在這支 parse 裡面，失敗才吃得到 ask() 的重問；
    搬到 ask() 回來之後做，重問永遠觸發不到（見 ai_utils.as_json 的註解）。
    """

    def parse(text):
        data = ai_utils.as_json(text, require=("extracts", "verdict"))

        # 一、形狀
        _check_objects(data["extracts"], EXTRACT_KEYS, "extracts")
        _check_objects(data["verdict"], AI_VERDICT_KEYS, "verdict")

        # 二、第 2 招的查表驗證
        _check_names_are_defined(data)

        # 三、第 1 招的來源驗證
        _check_values_come_from_log(data, log_text)

        # 四、第 2 招的查表填值
        data["verdict"] = [_fill_case(row) for row in data["verdict"]]
        return data

    return parse


def main():
    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass            # Python 3.6 以下沒有 reconfigure，就維持原狀

    log_path = os.path.join(_HERE, LOG_FILENAME)
    if not os.path.isfile(log_path):
        print("找不到 log：%s" % log_path, file=sys.stderr)
        return 1

    with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
        log_text = handle.read()

    if not log_text.strip():
        print("log 是空的：%s" % log_path, file=sys.stderr)
        return 1

    prompt = build_prompt(log_text)
    provider, url, share_code = ai_utils.split_connection(AI_CONNECTION)

    # 這幾行走 stderr，stdout 就只有 JSON，可以直接往後面接管線或存檔。
    print("log      : %s（%d 字元）" % (log_path, len(log_text)), file=sys.stderr)
    print("端點     : %s" % url, file=sys.stderr)
    print("shareCode: %d 字元" % len(share_code), file=sys.stderr)
    print("prompt   : %d 字元" % len(prompt), file=sys.stderr)
    print("規則     : %d 條（%s）" % (len(ITEM_NAMES), "、".join(ITEM_NAMES)),
          file=sys.stderr)
    print("案例     : %d 個（%s）" % (len(CASE_TABLE), "、".join(sorted(CASE_TABLE))),
          file=sys.stderr)

    try:
        data = ai_utils.ask(
            url, prompt,
            share_code=share_code,
            api_key=AI_API_KEY,
            timeout=AI_TIMEOUT_SECONDS,
            retries=AI_RETRIES,
            verify_ssl=AI_VERIFY_SSL,
            parse=make_parser(log_text),
            reask=AI_REASK,
        )
    except ai_utils.AiError as exc:
        print("AI 呼叫失敗（%s）：%s" % (getattr(exc, "code", "AI"), exc),
              file=sys.stderr)
        return 1

    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
