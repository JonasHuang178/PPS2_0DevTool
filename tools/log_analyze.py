#!/usr/bin/env python3
"""讀同目錄下的 test.log，交給 AI 擷取關鍵訊息並判定所屬案例，輸出 JSON。

一次 AI 呼叫同時做兩件事：
  1. 照 EXTRACTS 裡用自然語言寫的規則，在 log 裡找關鍵訊息。
  2. 照 CASES 裡的案例清單判定這份 log 命中哪些案例（可以多筆）。

輸出形狀（兩段都是物件陣列，都可以多筆）：

    {
      "extracts": [                        # 關鍵訊息
        {
          "item":  "測試模式",             # 哪一條規則（= 該條的「項目名稱」）
          "value": "debug mode",           # 從 log 裡取到的原文
          "text":  "此測試模式為 `debug mode`"   # 給人看的句子
        }
      ],
      "verdict": [                         # 案例判定
        {
          "case_id":    "CASE-001",        # 案例編號
          "case_name":  "測試案例失敗",     # 案例名稱
          "root_cause": "……",              # 根本原因（照抄案例說明）
          "action":     "……",              # 處理方式（照抄案例說明）
          "evidence":   "……"               # 判定依據（log 原文）
        }
      ]
    }

兩段都用物件而不用陣列：欄位會隨需求增加（以後可能要加行號、時間戳、嚴重度），
用物件的話下游是靠鍵名取值（row["value"]、row["case_id"]），加欄位不會動到既有
程式；形狀一致也讓模型比較不會把兩段搞混。

規則都用自然語言寫在 EXTRACTS 與 CASES 兩個字串常數裡，要新增就往裡面加一段，
程式碼不用動。AI 呼叫一律走 scripts/script_utils/ai_utils.py。

    pip install requests
    python tools/log_analyze.py
    python tools/log_analyze.py > result.json      # stdout 只有 JSON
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

# AI 回的 JSON 格式不符（不是 JSON、缺鍵、欄位型別不對）時重問幾次。
AI_REASK = 1

# 關鍵訊息沒找到時，要不要輸出一筆標示。False 就叫 AI 安靜略過那一條。
REPORT_MISSING = True

# 物件出現清單外的鍵時，要不要當成格式錯誤（extracts 與 verdict 都適用）。
# True＝嚴格，多一個鍵就重問；False＝寬鬆，多的鍵照原樣留著。
# 嚴格的代價是重問要花錢花時間，寬鬆的代價是下游可能收到沒預期的欄位。
STRICT_KEYS = True

# ===========================================================================
# 輸出的欄位定義。這兩段同時當三件事用：寫進 prompt 告訴 AI 鍵名與順序、
# 當程式碼裡的結構文件、當形狀驗證的依據。改這裡等於改下游介面。
#
# 每一列是 (JSON 鍵名, 中文標籤, 給 AI 的說明)。
# 鍵名刻意用小寫英文：JSON 的慣例、下游不管什麼語言都好接、也不怕編碼問題。
# 中文只出現在值裡，所以人看 JSON 一樣看得懂。
# 要加欄位就在對應的清單裡加一列，prompt 與驗證會自動跟上。
# ===========================================================================

EXTRACT_SCHEMA = [
    ("item", "項目名稱", "這一筆是哪一條關鍵訊息，照抄該條規則的「項目名稱」"),
    ("value", "取到的值", "從 log 裡取到的原文；該條一次都沒命中時給空字串"),
    ("text", "輸出句子", "照該條規則的「輸出條件」或「輸出」欄位組出來的句子"),
]

VERDICT_SCHEMA = [
    ("case_id", "案例編號", "命中的案例編號，例如 CASE-001；判不出來時給 UNKNOWN"),
    ("case_name", "案例名稱", "照抄該案例的「案例名稱」"),
    ("root_cause", "根本原因", "照抄該案例的「根本原因」，不要改寫或補充"),
    ("action", "處理方式", "照抄該案例的「處理方式」，不要改寫或補充"),
    ("evidence", "判定依據", "支撐這一筆的那一行 log 原文"),
]

EXTRACT_KEYS = [key for key, _label, _note in EXTRACT_SCHEMA]
VERDICT_KEYS = [key for key, _label, _note in VERDICT_SCHEMA]

# ===========================================================================
# 關鍵訊息：用自然語言描述要在 log 裡找什麼、從哪裡取到哪裡、輸出成什麼句子。
#
# 一條一個區塊，五個欄位：
#   項目名稱：這條在找什麼。會原樣填進輸出的 item 鍵，也是下游認規則用的值。
#   怎麼找　：用什麼特徵定位到那一行，把 log 裡的字串原文用雙引號框起來最準。
#   要取什麼：講明白取值的「起點」與「終點」—— 這是最關鍵的一欄，
#             說不清楚 AI 就會自己猜，可能多吃逗號、少吃空格、或整行都給你。
#             寫法訣竅：先講界線，再附一個實例說「要取到的是 X，不是 Y」。
#   多筆處理：「只取第一個」或「全部列出」。
#             整份 log 理當只有一個值的（模式、版本）用前者；
#             多筆本身就是資訊的（裝置、失敗測項）用後者。
#   輸出條件：選填。要「依內容講不同的話」就寫這一欄，一個條件一行，格式是
#             「- 如果<條件>，輸出：<句子>」。條件依序評估，第一個成立的就用，
#             後面的不再看。條件可以講「取到的值」，也可以講整份 log 裡有什麼，
#             還可以講「這一條一次都沒命中」。沒寫這一欄就一律用「輸出」那句。
#             **順序照「資料不存在 → 存在且符合 → 存在但不符合」排。**
#             因為負面條件（「值不包含 X」）在 value 是空字串時也成立，
#             「沒命中」排到後面就會被它搶走，講出過度斷定的話。
#   輸出　　：給人看的句子，<取到的內容> 會被換成取到的值，其餘文字照抄。
#             有「輸出條件」時，這一句是**預設值** —— 所有條件都不成立才用它。
#
# 要新增項目就再貼一個區塊，程式碼不用改。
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
# 案例說明：目前寫死在這裡。加案例就加一段，格式照抄即可。
# 每個案例的「案例編號 / 案例名稱 / 根本原因 / 處理方式」就是 AI 要照抄
# 進輸出的固定內容，AI 只負責挑中哪些，不要自己改寫這些欄位的文字。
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

# 判不出任何案例時要輸出的那一筆。鍵必須跟 VERDICT_SCHEMA 一致。
UNKNOWN_VERDICT = {
    "case_id": "UNKNOWN",
    "case_name": "無法判定",
    "root_cause": "無法判定",
    "action": "請人工檢視這份 log",
    "evidence": "",
}

# 這一句會依 REPORT_MISSING 換掉，控制沒命中的項目要不要輸出。
MISSING_RULE_ON = ("如果某一條關鍵訊息在 log 裡一次都沒命中，仍要輸出一筆：item 是該條的項目名稱，value 是空字串，"
                   "text 的決定方式是——該條的「輸出條件」裡有針對「沒命中」的條件成立時用那一句，"
                   "否則用「未找到：該條的項目名稱」。")
MISSING_RULE_OFF = "如果某一條關鍵訊息在 log 裡一次都沒命中，就不要為它輸出任何一筆。"

PROMPT_TEMPLATE = """你是一個 log 分析助手。請對下面這份 log 做兩件事：擷取關鍵訊息、判定所屬案例。

第一件事 —— 擷取關鍵訊息，結果放進 extracts：
「關鍵訊息清單」裡每一條都有「項目名稱」、「怎麼找」、「要取什麼」、「多筆處理」、「輸出」這幾個欄位，有些還有選填的「輸出條件」，請嚴格照著做：
1. 先照「怎麼找」在 log 裡定位。
2. 再照「要取什麼」描述的起點與終點取值 —— 界線以那一條寫的為準，不要自己擴大或縮小範圍。
3. 取到的內容必須是 log 裡的原文，原樣保留大小寫（前後空白去掉），不要翻譯、不要改寫、不要自行補字或補單位。
4. 「多筆處理」寫「只取第一個」的，命中幾次都只輸出一筆，取 log 裡第一次出現的那一個；寫「全部列出」的，命中幾次就輸出幾筆，依在 log 裡出現的順序。
5. 句子要用哪一句，照這個順序決定：
   a. 該條有「輸出條件」時，由上而下逐條判斷，第一個成立的就用它的句子，後面的不再看。條件可能是在講取到的值，也可能是在講整份 log 裡有沒有某個字串，兩種都要照字面判斷，不要自己加條件也不要自己放寬。
   b. 所有條件都不成立（或該條沒寫「輸出條件」）時，用「輸出」那一句。
   c. 句子裡用 <取到的內容> 標示的地方換成該筆取到的值，其餘文字（包含反引號）照抄，不要改寫。
6. extracts 的每一筆是一個物件，只有這 {extract_count} 個鍵，不要多也不要少：
{extract_key_doc}
7. extracts 的排序：照「關鍵訊息清單」的條目順序，同一條的多筆連在一起、依 log 出現順序。
{missing_rule}
不要輸出清單裡沒有的項目，也不要自己推論 log 裡沒寫的事情。

第二件事 —— 判定所屬案例，結果放進 verdict：
1. 只能從「案例清單」裡選，不可以自己發明案例。符合幾個案例就輸出幾筆，不要勉強只挑一個，也不要把不符合的硬湊進來。
2. 同一個案例在 log 裡命中多次時，合併成一筆，evidence 放第一次命中的那一行。
3. verdict 的每一筆是一個物件，只有這 {verdict_count} 個鍵，不要多也不要少：
{verdict_key_doc}
4. verdict 的排序：照各筆 evidence 在 log 裡出現的先後。
5. 如果沒有任何案例符合，verdict 就只輸出這一筆：
{unknown_verdict}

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

# 形狀參考用的範例。內容是假的，只為了讓 AI 看清兩段的鍵名與巢狀深度。
OUTPUT_EXAMPLE = """{
  "extracts": [
    {"item": "測試模式", "value": "debug mode", "text": "（照該條的輸出條件或輸出欄位組出來的句子）"},
    {"item": "連接裝置", "value": "COM7", "text": "此次連接的裝置為 `COM7`"},
    {"item": "連接裝置", "value": "COM8", "text": "此次連接的裝置為 `COM8`"},
    {"item": "失敗的測項", "value": "", "text": "未找到：失敗的測項"}
  ],
  "verdict": [
    {
      "case_id": "CASE-001",
      "case_name": "測試案例失敗",
      "root_cause": "（照抄案例的根本原因）",
      "action": "（照抄案例的處理方式）",
      "evidence": "（支撐這一筆的 log 原文）"
    },
    {
      "case_id": "CASE-003",
      "case_name": "連線逾時",
      "root_cause": "（照抄案例的根本原因）",
      "action": "（照抄案例的處理方式）",
      "evidence": "（支撐這一筆的 log 原文）"
    }
  ]
}"""

# ===========================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))

from script_utils import ai_utils          # noqa: E402  （掛好路徑才 import）


def _key_doc(schema):
    """把欄位定義攤成 prompt 裡那段鍵名說明。"""
    return "\n".join(
        '   - "%s"（%s）：%s' % (key, label, note)
        for key, label, note in schema
    )


def build_prompt(log_text):
    """把關鍵訊息清單、案例清單、形狀範例與 log 全文組成一個 prompt。"""
    return PROMPT_TEMPLATE.format(
        extract_count=len(EXTRACT_SCHEMA),
        extract_key_doc=_key_doc(EXTRACT_SCHEMA),
        verdict_count=len(VERDICT_SCHEMA),
        verdict_key_doc=_key_doc(VERDICT_SCHEMA),
        missing_rule=MISSING_RULE_ON if REPORT_MISSING else MISSING_RULE_OFF,
        unknown_verdict=json.dumps(UNKNOWN_VERDICT, ensure_ascii=False, indent=2),
        extracts=EXTRACTS.strip(),
        cases=CASES.strip(),
        example=OUTPUT_EXAMPLE,
        log=log_text.strip(),
    )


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


def parse_reply(text):
    """把 AI 的回覆轉成 dict，順便把兩段的形狀驗完。

    形狀檢查要跟 as_json 串在同一個 parse 裡傳給 ask()，驗證失敗才吃得到重問；
    分兩段做的話，第二段的失敗發生在 ask() 之外，重問永遠觸發不到。
    """
    data = ai_utils.as_json(text, require=("extracts", "verdict"))
    _check_objects(data["extracts"], EXTRACT_KEYS, "extracts")
    _check_objects(data["verdict"], VERDICT_KEYS, "verdict")
    return data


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

    try:
        data = ai_utils.ask(
            url, prompt,
            share_code=share_code,
            api_key=AI_API_KEY,
            timeout=AI_TIMEOUT_SECONDS,
            retries=AI_RETRIES,
            verify_ssl=AI_VERIFY_SSL,
            parse=parse_reply,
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
