#!/usr/bin/env python3
"""依照 Confluence 上定義的規則分析一份 log，輸出額外資訊與案例判定。

規則不寫在這個檔案裡，而是讀 get_rules.py 收下來的 JSON，
動態組出額外資訊規則與案例清單。一次 AI 呼叫同時完成兩件事：

    1. 依照額外資訊規則，在 log 裡找出指定的值。
    2. 依照案例清單，判定這份 log 命中哪一個案例。

用法 —— 預設是兩步，log 先由 show_log.py 切好段：

    python tools/show_log.py mylog.log --json --text > 01_log.json
    python tools/make_report.py --log-json 01_log.json -o 03_report.json

切段的規則（邊界長什麼樣、哪一行算哪一段）只有 show_log.py 和它底下的
script_utils/pps_log_utils.py 在碰，所以這支看到的是已經切好的段落。
--text 不能省：沒有每一段的原文就組不出 prompt，也沒辦法把 AI 的回答拿去跟
log 比對（見下面的「值的來源檢查」）。

    # 兩份 JSON 合起來：切好的 log + 收下來的規則
    python tools/make_report.py --log-json 01_log.json
    python tools/make_report.py --log-json 01_log.json -o 03_report.json

    # 指定判定哪一段（不給就自動挑）
    python tools/make_report.py --log-json 01_log.json --phase pre

    # 只看切段和 prompt，不呼叫 AI
    python tools/make_report.py --log-json 01_log.json --dry-run

    # 只把 log 裡讀到的東西印成 JSON（判定、每一段的原文），不讀規則
    python tools/make_report.py --log-json 01_log.json --facts

一步也可以跑 —— 給 log 的路徑，這支就自己切段。結果和兩步**逐位元組相同**
（兩條路在 main() 裡匯合成同樣的 doc、log 原文、log 路徑）。臨時看一份 log 比較
快，但不會留下 01_log.json，報告上也看不出配的是哪一份切段結果：

    # 不給 log 來源就用設定區的 LOG_FILENAME
    python tools/make_report.py
    python tools/make_report.py mylog.log
    python tools/make_report.py ~/logs/run42.log

規則那一邊：

    # 先去 Confluence 收規則（覆寫 RULES_JSON），再分析
    python tools/make_report.py --paths "v1.0, ssd, feat, p1" --log-json 01_log.json
    python tools/make_report.py --paths "v1.0, ssd" --paths "v2.0, sd"

    # 臨時讀別的規則檔，不連線、不動 RULES_JSON
    python tools/make_report.py --rules other_02_rules.json --log-json 01_log.json

--paths 會轉交給 get_rules.py：路徑的寫法、層數檢查
（PATH_DEPTH）、走不到時的處置（STRICT_PATHS）都由那一支決定。這裡只多做一件
事 —— 收集腳本回 2（什麼都沒產出）時就不分析。少收一頁的規則拿去分析不會報錯，
只會得到一個看不出異常的錯答案。

不給 --paths 就完全不連線，只讀 RULES_JSON 指到的檔案。


規則的處理方式
--------------

流程是「JSON → 規則文字 → 解析」，而不是「JSON 直接轉成資料結構」。多繞這一圈
的原因有三個：

  * 那段規則文字就是送給 AI 的 prompt 本體。規則既要給 AI 看、又要給程式查句子
    樣板，兩邊共用同一份文字才不會各自飄移。
  * 編號是否連續、條件與輸出是否配得起來、項目名稱是否重複，這些檢查都寫在解析
    裡。走同一條路，Confluence 上的規則就享有同樣的把關。
  * 來回一致可以驗證：JSON 組出的文字解析回來，必須和 JSON 說的一致。

讀不到 JSON 時（檔案不存在、格式壞掉、沒有任何規則）**直接失敗，不分析**。這個
檔案裡一條規則都沒有 —— 額外資訊與案例全部來自 Confluence。以前讀不到會退回一
份內建規則並標明，但那條路最後只會生出「看起來完全正常的錯答案」：報告照出、
欄位照填、判定也有，只有判斷依據是別人的。要讓它跑，就先讓 Confluence 那一邊
通。


log 的三個階段
--------------

一份 log 是一次執行的完整紀錄，裡面有五段：

    front_info   Pattern／Log／Device／Git 那些欄位，沒有 timestamp
    pre          pre-process()
    main         main-process()
    post         post-process()
    back_info    [Summary]，沒有 timestamp

切段的事**全部**交給 script_utils/pps_log_utils.py —— 邊界長什麼樣、結束那一行
算哪一段，都寫在它的 SECTION_RULES 裡。邊界是**階段標記**（`----> Start Test....`
／`----> Run Pattern....`／`----> Exit Test....`，各自還有一個加上 Pass 或 Fail
的結束標記）；72 個 `=` 的分隔線**不是邊界**，只是內容。要看一份 log 被切成什麼
樣，跑 tools/show_log.py。

中間整段沒跑到是**正常的** —— pre 判定 FAIL 就不會有 main。那種 log 是完整的，
少的那一段在 skipped_sections 裡，不是 truncated_at。

判定哪一段，就用哪一份案例清單：

    pre    phase_cases.pre   ← Confluence 上的「Pre-process」頁
    main   cases             ← 測項頁那四層（v1.0 / ssd / feat / p1）
    post   phase_cases.post  ← 「Post-process」頁

這是**一對一、不交集**的：Pre-process 頁的案例只用在 pre、Post-process 頁的只用
在 post，其餘所有 Confluence 頁面都屬於 main。front_info 與 back_info 不屬於任何
階段，永遠不會被選到（它們沒有案例清單）。

哪一段算失敗，**從 JSON 直接讀**：`pps_log_utils` 把每一段結束標記的後綴
（`----> Run Pattern....Fail`）取成 `sections.<段>.verdict`，值是 `PASS` 或
`FAIL`。post 自己沒有那樣的結束標記，它的判定由底下的 exit_test 與
create_server_result 彙總（任一個 Fail 就算 post Fail），同樣已經在那個鍵裡。

那一段斷在半路（結束標記還沒印出來）時改看 `truncated_at` —— 同樣是 JSON 裡的
鍵。**這一支不掃 log 原文**：讀不到判定就停下來講清楚，不猜也不默默放過，因為
猜錯的症狀是某一段被判成過了而報告上看不出任何異狀。`--phase` 可以手動指定，
不走自動判斷。

它的 parse_text() 回的 test_result 是**整次執行**的判定（post **之後**那個結果
區塊裡的 `[Test Pass ]` / `[Test Fail ]`），不是某一段的 —— 拿它來挑段落的話，三段會得到
同一個答案，而要挑的是「哪一段壞的」。

額外資訊與案例判定送進 prompt 的範圍**不一樣**：

  * 判 main 時送**整份** log。額外資訊的規則可能指到 front_info 的欄位（Device
    Name、SHA 之類），只送 main 的話那些一條都取不到。判定的範圍靠 prompt 裡
    明講的行號，加上程式端的落點檢查（下面第 5 層）。
  * 判 pre／post 時只送那一段，而且 prompt 只剩「判定案例」那一半 —— 那兩頁上
    沒有額外資訊表，所以報告裡也不會有 [額外資訊] 區塊。[測項說明] 仍然會印：
    那講的是這個測項在做什麼，和哪一段失敗無關。

三份清單之間不互相頂替：判 pre 時讀不到 Pre-process 那一頁的清單就失敗，不會拿
main 的案例去判 pre。

**清單是空的一律不算錯誤**，哪一份都一樣（extracts、cases、phase_cases.pre、
phase_cases.post）—— 那表示 Confluence 上那一頁還沒寫。這一支照跑完，缺的那
一半在報告上寫明，其餘欄位照出：

  * 只缺案例 → prompt 只剩「第一件事」（PROMPT_TEMPLATE_EXTRACTS_ONLY），額外
    資訊照問照出；判定那一筆寫 NO_CASES_CASE，不問 AI（清單是空的就沒有東西
    可選）。
  * 只缺額外資訊 → prompt 只剩「第二件事」（PROMPT_TEMPLATE_CASES_ONLY），案例
    照判；[額外資訊] 那一區**整區不出現**，不是「0 筆」—— 0 筆看起來像這次沒
    命中，而實際上是根本沒有那張表。貼用文字那一邊靠報告 JSON 的 extract_rules
    分辨這兩件事。
  * 兩邊都缺 → 連 AI 都不呼叫，報告就只剩 log 自己講的那些事實（判定段落、整次
    的判定、執行時間、device／pattern 那十幾格欄位）。那些照樣有用。

所以規則的內容**少到什麼程度都不會讓這一支失敗**。會失敗的是收不到規則（路徑
走不到、JSON 讀不開）、以及 log 本身讀不了或切不出階段。

AI 那一通呼叫失敗（逾時、連不上、回來的形狀重問完還是不對）**也不會讓它失敗** ——
報告照出，判定那一筆寫 AI_FAILED_CASE，回傳 0（見設定區的 AI_FAIL_REPORT）。理由
一樣：log 自己講的那些事實不經過 AI。


輸入的規則 JSON
---------------

get_rules.py 的輸出：

    {
      "extracts": [{"id", "item", "how", "what", "multiple",
                    "default_output", "conds": [{"number", "condition",
                                                 "output"}], "source"}],
      "cases":    [{"id", "name", "match", "root_cause", "action", "source",
                    "jira"（純紀錄欄，沒填就沒有這個鍵）}],
      "phase_cases": {"pre": [同 cases 的形狀], "post": [...]},
      "notes":    [{"text", "source"}]
    }

cases 的順序就是優先順序（SINGLE_VERDICT 開著時，好幾個案例都成立要挑先定義的
那一個），所以 JSON 裡的順序會原樣保留。

"jira" 不會被讀取。它是 Confluence 上「JIRA 連結」那一欄的值，收進 JSON 只為了
留紀錄，不進 prompt、不影響判定。認不得的鍵一律略過，因此收集腳本日後再增加純
紀錄欄（CASE_OPTIONAL_FIELDS），本程式不必跟著改。

"notes" 是 Confluence 上「測項說明」那一段（只有階層最後一層會寫），會印在報告
的 [測項說明] 區塊，但同樣不進 prompt、不參與判定。沒有這一段就整個區塊不出現。

"phase_cases" 是 Pre-process 與 Post-process 兩頁的案例清單，只在判那一段時讀。
舊版收集腳本產的 JSON 沒有這個鍵 —— 判 main 不受影響，判 pre／post 會直接失敗並
叫人重跑一次收集腳本。


輸出
----

stdout 只有給人看的那段報告。要同時留一份檔案就給 -o（或填設定區的
REPORT_OUT），寫出來的 JSON 形狀：

    {
      "title", "log", "rules_source",
      "notes":    [{"text", "source"}],
      "extracts": [{"item", "value", "text"}],
      "verdict":  [{"case_id", "case_name", "root_cause", "action",
                    "evidence"}],
      "report":   "整段報告原文，和 stdout 印出來的逐字相同"
    }

同時放兩種形狀是刻意的：人要整段排版好的文字，程式要欄位，而兩者出自同一次分析，
不會對不起來。AI 回的 conds（它選了哪幾個編號）不寫進去 —— 那是過程，不是報告的
內容。寫檔失敗不會讓整支失敗，只在 stderr 標明，因為報告已經印出來了。


AI 回覆的把關
-------------

能用程式決定的事就不交給 AI，共五層：

  1. 值的來源檢查：AI 回的 value 必須真的出現在 log 裡，evidence 必須是 log 的
     完整一行。憑空捏造的值當場擋下、觸發重問。
  2. 案例欄位查表：case_name、root_cause、action 不由 AI 回，由程式拿 case_id
     去案例清單查表填入。AI 只負責挑編號。
  3. 筆數限制：SINGLE_VERDICT 開著時 verdict 只接受一筆，超過就擋下、觸發重問。
  4. 句子組裝：extracts 的 text 不由 AI 回，AI 只回「哪幾條輸出條件成立」的編號，
     程式拿編號去查該規則的句子樣板，自己把值填進去組出句子。
  5. 證據的落點：evidence 必須落在這次判定的那一段的行號範圍裡。判 main 的時候
     整份 log 都在 prompt 裡，所以「拿 post 的某一行來判定 main」是驗得出來的 ——
     而不驗就看不出來：案例編號是真的、句子通順、依據也真的是 log 裡的一行。

剩下的風險只有一種：AI 選錯編號，於是得到一句格式完美但判斷不對的話。那本來就是
要 AI 做的判斷，程式驗不了。
"""

import argparse
import json
import os
import subprocess
import sys

# ===========================================================================
# 設定區：以下都寫死，部署前請改成實際的值
# ===========================================================================

AI_CONNECTION = "openai:https://ai.example.com/api/external/v1/chat:PUT_YOUR_SHARE_CODE_HERE"
AI_API_KEY = "PUT_YOUR_API_KEY_HERE"
AI_VERIFY_SSL = False
AI_TIMEOUT_SECONDS = 120
AI_RETRIES = 1

# 一步跑完、又沒給 log 路徑時要分析哪一份。相對於這個檔案所在的資料夾
# （tools/）。走 --log-json（預設的跑法）時用不到這一個。
LOG_FILENAME = "test.log"

# 規則 JSON 寫在哪、從哪讀，相對於這個檔案所在的資料夾（tools/）。**寫死**。
#
# 預設值和 get_rules.py 的 OUTPUT_JSON 是同一個地方，所以
# 兩支接得上，不用各自改。
#
#   不給 --paths  →  直接讀這個檔（規則是上一次收下來的）
#   給了 --paths  →  先去 Confluence 收，**覆寫**這個檔，再讀它
#
# 命令列的 --rules 可以臨時指到別的檔（例如比對兩份規則的差別）。
RULES_JSON = "02_rules.json"

# 要不要把報告再寫成一個 JSON 檔。**空字串＝不寫**，只印在 stdout（原本的行為）。
#
# 寫死的相對路徑是相對於這個檔案所在的資料夾（tools/），和 RULES_JSON 一致 ——
# 寫死的設定要「從哪裡跑都一樣」，不然換個目錄跑就多出一個檔，兩個看起來都成功。
# 命令列的 -o 優先，而且照一般習慣相對於執行時的工作目錄。
#
# 檔案裡同時放兩份東西（見 build_report_json）：
#   "report"   給人看的報告原文，和 stdout 印出來的逐字相同
#   其餘欄位    同一份報告的結構化資料，給程式接下一棒用
#
# 兩份都放是因為這兩種讀者要的東西不一樣，而且都從同一次分析來，不會對不起來：
# 人要的是整段排版好的字，程式要的是欄位。只放前者，接手的人得去剖析中文排版；
# 只放後者，就不是「把報告輸出成檔案」了。
REPORT_OUT = ""

# --paths 時要叫哪一支去收。同樣相對於 tools/。
#
# 刻意**不**在這裡放一份 PATHS 設定：那支腳本的設定區已經有 PATHS、ROOT_PAGE、
# SPACE_KEY、PATH_DEPTH、STRICT_PATHS 一整組，在這裡再放一份，兩邊遲早會不一樣，
# 而「規則少收了一頁」是不會報錯的 —— 分析照跑，只是答案悄悄變了。要寫死路徑就
# 寫在那一支的 PATHS 裡，這裡不給 --paths 的時候也就不會去連線。
COLLECTOR = "get_rules.py"

# 讀不到 JSON（不存在、壞掉、空的、沒有任何規則）時就直接失敗 —— 沒有開關，
# 因為這個檔案裡沒有別的規則可以退回。判斷依據只有一個來源：Confluence。
AI_REASK = 1

# 額外資訊沒找到時，要不要輸出一筆標示。
REPORT_MISSING = True

# 物件出現清單外的鍵時，要不要當成格式錯誤。
STRICT_KEYS = True

# verdict 只接受一筆。案例清單可以定義很多個案例，但一份 log 只會得到一個判定
# —— 好幾個案例都成立時，以 CASES 裡先定義的那一個為準（清單順序＝優先順序）。
# AI 回超過一筆就擋下、觸發重問。
# 設成 False 會回到「符合幾個案例就回幾筆」，prompt 與檢查都會跟著換。
SINGLE_VERDICT = True

# --- log 的段落與階段 -----------------------------------------------------

# log 切成五段（front_info / pre / main / post / back_info）的事交給
# script_utils/pps_log_utils.py —— 邊界長什麼樣、結束那一行算哪一段，都寫在它的
# SECTION_RULES 裡，這個檔案不重寫一份。要看一份 log 被切成什麼樣，跑：
#
#     python tools/show_log.py <log>            切段摘要
#     python tools/show_log.py <log> --markers  某一段切不開時看邊界差在哪
#
# （那一支是從 claude/add-log-info-tab 拿過來的，只多了一個 --text）
#
# 這張表只決定「哪一段用哪一份案例清單」。值是規則 JSON 裡的案例來源：
#
#   ""      用 cases（測項頁那四層，例如 v1.0 / ssd / feat / p1）
#   "pre"   用 phase_cases.pre（Confluence 上的 Pre-process 頁）
#   "post"  用 phase_cases.post（Post-process 頁）
#
# front_info 與 back_info 不在這張表裡，所以永遠不會被選到。那兩段沒有
# timestamp，是 Pattern／Log／Device／Git 那些欄位的所在，不屬於任何一個執行
# 階段，Confluence 上也沒有對應的案例清單。
#
# **順序有意義**：自動判斷時照這個順序找第一個失敗的段落。
SECTION_PHASES = (
    ("pre",  "pre"),
    ("main", ""),
    ("post", "post"),
)

# 階段代號 → Confluence 上那一頁的標題。只用在錯誤訊息裡（「那一頁還沒寫」要講
# 得出是哪一頁）。真正決定哪一頁算哪一階段的是收集腳本的 PHASE_PAGES，不是這裡
# —— 這裡改了不會讓收集端換一頁去讀。
PHASE_PAGE_NAMES = {
    "pre":  "Pre-process",
    "post": "Post-process",
}

# --- 哪一段算失敗：**只看 JSON** ----------------------------------------
#
# 這一支不再自己去看 log 原文。判斷只用 JSON 裡的三個鍵：
#
#   sections.<段>.verdict   那一段自己的判定，"PASS" 或 "FAIL"。
#                           pps_log_utils 從結束標記的後綴取出來的 ——
#
#                               ----> Run Pattern....Fail
#                                     ↑ main 的最後一行，判定就在這裡
#
#                           post 自己沒有帶後綴的結束標記，它的判定由底下兩個
#                           小區域彙總（exit_test 與 create_server_result 任一
#                           個 Fail 就算 post Fail），同樣已經在這個鍵裡。
#   sections.<段>.present   整段沒跑到的不算它失敗 —— pre 判定 FAIL 時沒有
#                           main，而失敗的是 pre，不是那個根本沒開始的 main。
#   truncated_at            log 斷在這一段。那一段沒印出結束標記，所以沒有判定
#                           可讀，但那次執行確實沒跑完。
#
# **為什麼不自己掃 log**：掃出來的東西和 log 自己說的不是同一回事，而兩者不一
# 致時掃出來的那個會贏 —— 錯得很安靜。原本掃的是 level 為 ERR 的行，兩個實際
# 挑錯的例子：
#
#   * main 裡有一行 ERR 但重試成功，log 自己說 `----> Run Pattern....Pass`，
#     真正壞的是 post。掃 ERR 判到 main，拿測項頁的案例去判一段其實過了的
#     內容，而報告看起來完全正常（這一種連警告都沒有）。
#   * post 失敗但那一行印的是 WRN 不是 ERR。掃 ERR 三段都沒有，退回預設判
#     main —— 同樣是錯的那一段。
#
# 所以規則只有一個來源：切段與取判定都是 pps_log_utils 的事，這一支看到的是
# 已經切好、判定也已經取好的結果。log 的版面再改一次，要動的也只有那一邊。
#
# 讀不到判定時**不猜、不掃、不默默放過**，而是停下來講清楚（見
# unreadable_sections() 與 pick_section()）—— 猜一個意思的話，症狀是某一段被
# 判成過了而它其實沒跑完，而報告上看不出任何異狀。

# 判定的兩個值。比對前會 strip + upper，所以 log 那邊寫 Fail 或 FAIL 都收。
# 其他字（沒看過的判定）一律當成「讀不到」。
SECTION_VERDICT_PASS = "PASS"
SECTION_VERDICT_FAIL = "FAIL"

# 三段都沒有失敗時要判哪一段。整份 PASS 的 log 仍然要出一份報告，而額外資訊的
# 規則寫在測項頁上、屬於 main，所以預設是 main。
SECTION_DEFAULT = "main"

# --- log 自己講的判定 -----------------------------------------------------
#
# post **之後**有一個結果區塊，裡面有一行 [Test Pass ] / [Test Fail ]，由
# pps_log_utils.parse_test_result() 解出來，放在 doc["test_result"]。那個區塊是
# 靠判定那一行當錨點找的（往上往下各取最近的分隔線），不是數第幾條分隔線 ——
# post 之後還可能夾著 Dump register、Local log 之類的區塊，數量不固定。
#
# 這是 log 框架的規格，但它講的是**一整份**的成敗，不是某一段的 —— 所以它
# 不參與挑段落（拿它挑的話三段會得到同一個答案），只做兩件事：印在報告上、
# 和挑段落的結果互相對照。
#
# 對照不上時只警告、不改行為：兩邊問的是不同的問題（「這次測試過不過」與
# 「哪一段壞的」）。值得看一眼的是「log 說整份 FAIL，而三段都沒有失敗」——
# 那表示失敗的跡象在三段的判定和 ERR 都看不到，案例會拿 main 去判而結果
# 看起來正常。
WARN_ON_VERDICT_MISMATCH = True

# log 說 PASS 時，哪一種 verdict 算「過」。比對的是 test_result["verdict"]
# （pps_log_utils 把 log 裡的字轉成大寫之後的值）。
#
# 只列 PASS 而不是「不是 FAIL 就算過」：log 裡可能出現沒看過的判定（Abort
# 之類），而那種把它當成過，症狀是報告上寫著「通過」而測試其實沒跑完。
PASS_VERDICTS = ("PASS",)

# --- 吃現成的 log JSON -----------------------------------------------------
#
# --log-json 吃的是 show_log.py --json --text 產的那一份（也就是
# pps_log_utils.parse_text() 的回傳值，含每一段的原始行）。
#
# 這張清單是「最少要有哪些鍵」。少了就擋下來，而不是一路跑到「AI 什麼都沒抓
# 到」才出事 —— 那個症狀看起來像規則寫壞了，離成因很遠。
LOG_JSON_REQUIRED = ("schema_version", "source", "sections", "truncated_at")

# 吃進來的 schema_version 和現在這份 pps_log_utils 不一樣時要怎麼辦。
#
#   True   擋下來。
#   False  只警告，照跑。
#
# 預設只警告：版號累加的理由是「欄位增刪或改名」，而這支腳本只用 sections、
# source、truncated_at、test_result 這幾塊 —— 版號不同不表示這幾塊變了。擋下來
# 的代價是一份讀得動的 JSON 被拒絕，而那沒有替代路徑。
#
# 但一定要印 —— 版號不同而某一段讀不到的時候，那一行是唯一的線索。
STRICT_LOG_JSON_VERSION = False

# --facts 的 JSON 裡要帶 info 的哪幾組欄位。順序就是輸出的順序。
#
# 不是把 doc["info"] 整個倒出來：那邊的分組會隨 pps_log_utils 的規則表增減，
# 而這支腳本吐出去的 JSON 是給別人接的 —— 列出來的話，上游多一組欄位不會
# 無聲地改變這裡的輸出形狀。
#
# stage 是各段自己的判定（pre / main / post 各一個字串，加上最早失敗的那一段）。
# 它和 log 那一組不一樣：log 是**整次執行**的判定，stage 是一段一段的。舊版面
# 產的 JSON 沒有這一組，取不到時就是空的 dict —— 不會因此壞掉。
FACTS_INFO_GROUPS = ("log", "stage", "device", "pattern", "git_pattern")

# --- 值的來源檢查 ---------------------------------------------------------

CHECK_VALUE_IN_LOG = True
CHECK_EVIDENCE_IS_LINE = True

# evidence 要落在這次判定的那一段裡。
#
# 判 main 的時候 prompt 送的是**整份** log（額外資訊的規則可能指到 front_info
# 那些欄位），所以光靠上面那一條「evidence 是 log 裡的完整一行」擋不住「引用了
# 別一段的行」—— 而那種錯答案在報告上看起來完全正常：案例對、句子通順、依據也
# 真的是 log 裡的一行，只是那一行屬於 post 而不是 main。
CHECK_EVIDENCE_IN_SECTION = True

# 比對時把連續空白視為一個空白。log 裡打了兩個空白、AI 回一個，不該算幻覺。
COLLAPSE_WHITESPACE_WHEN_CHECKING = True

# --- 案例欄位查表 ---------------------------------------------------------

CHECK_ITEM_NAME = True

# ===========================================================================
# 欄位定義
#
# 注意 extracts 也分成兩組了：
#   AI_EXTRACT_SCHEMA  —— 要 AI 回的：item / value / conds
#   EXTRACT_KEYS       —— 最終輸出的：item / value / text
# text 由 _render_rows() 用樣板組出來，conds 不會出現在輸出裡。
# 一筆 AI 回的資料裡 conds 有幾個編號，就展開成幾筆輸出。
# ===========================================================================

AI_EXTRACT_SCHEMA = [
    ("item", "項目名稱", "這一筆是哪一條額外資訊，照抄該條規則的「項目名稱」，必須是清單裡定義過的名稱"),
    ("value", "取到的值", "從 log 裡取到的原文，必須真的出現在 log 裡；該條一次都沒命中時給空字串。"
                        "該條的「要取什麼」說要取兩個以上的值時，改回字串陣列，依它講的順序放"),
    ("conds", "成立的輸出條件編號", '陣列，放**全部**成立的輸出條件編號，字串形式，'
                                  '依編號由小到大，例如 ["1"] 或 ["1", "3"]；'
                                  '所有條件都不成立（或該條沒有輸出條件）時給 ["0"]；'
                                  '該條一次都沒命中而且沒有任何「沒命中」條件成立時給 ["X"]；'
                                  '"0" 與 "X" 只能單獨出現，不可以和別的編號放在一起；'
                                  '不可以給空陣列'),
]

AI_VERDICT_SCHEMA = [
    ("case_id", "案例編號", "命中的案例編號，例如 CASE-001，必須是案例清單裡定義過的編號；判不出來時給 UNKNOWN"),
    ("evidence", "判定依據", "支撐這一筆的那一行 log 原文，必須是 log 裡的完整一行，不要拼接、不要改字"),
]

AI_EXTRACT_KEYS = [key for key, _label, _note in AI_EXTRACT_SCHEMA]
AI_VERDICT_KEYS = [key for key, _label, _note in AI_VERDICT_SCHEMA]

# 最終輸出的鍵。
EXTRACT_KEYS = ["item", "value", "text"]
VERDICT_KEYS = ["case_id", "case_name", "root_cause", "action", "evidence"]

# conds 裡的兩個特殊值，只能單獨出現。
COND_DEFAULT = "0"      # 所有條件都不成立 → 用「輸出」那一句
COND_MISSING = "X"      # 沒命中，且沒有針對沒命中的條件 → 用「未找到：項目名稱」

# 沒命中時的句子樣板。<項目名稱> 會被換成該條規則的項目名稱。
#
# 預設不帶 <項目名稱>：貼用文字那一邊的 EXTRACT_ITEM 已經把項目名稱印在每一行
# 前面了（"* {item}: {text}"），這裡再放一次會變成「* 測試模式: 未找到：測試模
# 式」。要讓這句單獨被引用也看得懂，就填回 "未找到：<項目名稱>"。
MISSING_TEMPLATE = "未找到"

# 樣板裡被換成取到的值的那個佔位字串。
VALUE_PLACEHOLDER = "<取到的內容>"

# 一條規則要取兩個以上的值時（例如 K-006 的版本號 + JIRA key），AI 的 value 改回
# 字串陣列，樣板就用帶序號的佔位字串指定要插哪一段 —— <取到的內容1> 是第一段。
# 不帶序號的 <取到的內容> 在陣列的情形下等於第一段，所以單值規則完全不受影響。
VALUE_PLACEHOLDER_INDEXED = "<取到的內容%d>"

# 取到的是**一整個區段**（程式碼、暫存器傾印、設定檔那幾行）時用這一組佔位字
# 串。和 <取到的內容> 的差別只在排版：區段會被圍在程式碼框裡，框裡的每一行原樣
# 保留縮排、不加項目符號（make_note.py 認同一組圍欄字串）。
#
# 寫法和 <取到的內容> 一樣：<區段1> 是第一段，不帶序號的 <區段> 等於第一段。
# 同一條規則可以兩種混用 —— 例如 "錯在 <取到的內容1>：<換行><區段2>"。
#
# 「要取什麼」要寫清楚是連換行一起取（見 samples/example_page.md 第九節）。值
# 多行照樣過得了「值必須出自 log」那一關：比對時兩邊的空白都會先收齊。
SECTION_PLACEHOLDER = "<區段>"
SECTION_PLACEHOLDER_INDEXED = "<區段%d>"

# 區段用什麼圍起來。這段文字最後是貼到 Jira 的 comment 上，所以用 Jira 的
# 程式碼巨集 —— **開頭和結尾都是 {code}**，Jira 沒有 {/code} 這種寫法（填了那
# 四個字會原樣印在票上）。
#
# 開頭想帶參數也行（{code:java}、{code:title=Dump}），結尾仍然是 {code}。要整段
# 不上色就兩邊都換成 {noformat}。
#
# **兩邊要一起改**：make_note.py 也有同名的兩個設定，它靠它們認出哪幾
# 行在框裡（框裡的行不加項目符號、縮排留著）。
CODE_FENCE_OPEN = "{code}"
CODE_FENCE_CLOSE = "{code}"

# 「輸出」那一格裡的換行記號。
#
# Confluence 的表格格子裡是可以按 shift+enter 換行的，但那個換行在這條路上活不
# 下來：收集腳本把格子裡的換行當成「第 1. 第 2. 段」的界線（_BREAK），而
# make_report 組 prompt 時又會把每個欄位收成一行（_one_line）—— 規則文字是
# 「一行一欄位」的格式，值裡有換行會被當成下一個欄位。所以換行要用一個**記號**
# 帶過來，由這裡換回真的換行。
#
# 記號寫成角括號的樣子，和那一格裡本來就有的 <取到的內容>、<項目名稱> 同一套 ——
# 填表的人不用學新東西。而且打錯是大聲壞的：寫成 <換行 > 的話那四個字會原樣印在
# 報告上，第一次就被看到，不像反斜線寫法是靜靜地不換行。
#
# **刻意不認 \n。** 反斜線在這裡是普通字元，因為輸出句子裡很可能有 Windows 路徑
# （D:\notes\temp 寫成 \n 就會從 D: 斷掉，而填表的人完全不會預期）。舊頁面還留著
# \n 的話程式會在 log 上提醒一行，見 OLD_BREAK_HINT。
#
# 換的是**樣板**，不是取到的值：值是 log 裡的原文，原封不動是它的要求（還要拿去
# 跟 log 比對）。設成 "" 就是整件事關掉，記號原樣印出來。
LINE_BREAK_MARK = "<換行>"

# 舊的反斜線寫法還留在「輸出」裡時提醒的那一句。%(ident)s 是規則編號、
# %(mark)s 是現在的記號。
# 設成 "" 就不提醒。
OLD_BREAK_HINT = ('額外資訊 %(ident)s 的「輸出」裡有 \\n —— 那不再是換行，'
                  '會原樣印出來；現在的換行記號是 %(mark)s')

# value 回陣列時，最終輸出的 value 用這個把各段接起來 —— 輸出的 JSON 形狀不變
# （value 永遠是字串）。來源檢查則是各段分開拿去跟 log 對，不是對接好的字串。
MULTI_VALUE_JOIN = "、"

# ===========================================================================
# 規則文字的格式
#
# 這個檔案裡**沒有**任何一條額外資訊、也沒有任何一個案例 —— 判斷依據全部來自
# Confluence：get_rules.py 收成 JSON，rules_text_from_json()
# 再把它組成下面這種文字。讀不到那份 JSON 就直接失敗（見 load_rules）。
#
# 以前這裡有一份內建的頂著，讀不到就退回去用。拿掉它是因為那條路生出來的是
# 「看起來完全正常的錯答案」：報告照排、欄位照填、判定也有，只有判斷依據是別
# 人的，而報告上唯一的線索是一行「規則來源」。缺規則該停下來，不該出一份。
#
# 組出來的那份文字是三件事的來源：
#   1. 送給 AI 的規則說明
#   2. item 的合法值清單（項目名稱）
#   3. **text 的句子樣板**（輸出清單裡的每一句）
# 所以要改句子，改的是 Confluence 上那一格，改完 prompt 與輸出一起變。
#
# 一條額外資訊組出來長這樣：
#
#     [額外資訊 K-001]
#     項目名稱：…
#     怎麼找：…
#     要取什麼：…
#     多筆處理：…
#     輸出條件：
#     1. 如果<條件>。
#     2. 如果<條件>。
#     輸出：
#     0. <所有條件都不成立時用的句子>
#     1. <條件 1 成立時用的句子>
#     2. <條件 2 成立時用的句子>
#
# 「輸出條件」與「輸出」是兩份各自編號的清單，靠編號配對。編號 0 保留給「所有
# 條件都不成立」，所以輸出清單一定要有 0，輸出條件裡則不可以出現 0。好處是一條
# 規則可能講出來的每一句話都排在同一個區塊裡，照編號一眼看完 —— 這些句子就是
# 最終輸出，看得清楚比什麼都重要。代價是編號要自己維護，所以載入時會檢查編號配
# 不配得起來（缺號、重號、跳號、多一句沒有條件的都會擋下），但**編號擺錯位置
# （該配 1 卻寫成 2）程式驗不出來** —— 那是語意，只有人看得出來。
#
# 沒有「輸出條件」的規則不會有清單，單行的 "輸出：<句子>" 就等於編號 0。
#
# 一個案例組出來長這樣。「案例名稱」、「根本原因」、「處理方式」三欄會被解析進
# CASE_TABLE，最終輸出直接用 Confluence 上的原文，AI 不經手：
#
#     [案例 CASE-001]
#     案例名稱：…
#     判定條件：…
#     根本原因：…
#     處理方式：…
#
# SINGLE_VERDICT 開著時，**案例清單的順序就是優先順序** —— 一份 log 同時踩到好
# 幾個案例（例如既有 Test Case Fail 又有 timed out）時，AI 要挑先定義的那一個。
# 那個順序來自 Confluence 表格的列序，所以「最該先處理的排前面」是頁面上的事，
# 不是這裡的事。判定條件寫得越不重疊，這個優先順序就越少派上用場。
# ===========================================================================


UNKNOWN_CASE_ID = "UNKNOWN"
UNKNOWN_CASE = {
    "case_name": "無法判定",
    "root_cause": "無法判定",
    "action": "請人工檢視這份 log",
}

# 案例清單是**空的**時候，報告上那一筆判定寫什麼。**哪一份清單都算**：階段頁
# （Pre-process／Post-process）的，和測項頁那四層的 cases，處置一樣。
#
# 清單空著**不算錯誤**：Confluence 上那些頁可能還沒寫。這一支照跑完，因為額外
# 資訊、判定段落、整次的判定、執行時間、device／pattern 那十幾格欄位都還是有用
# 的 —— 為了缺一份案例清單把它們全部丟掉不划算，而使用者要的常常正是那些。
#
# 判定那一半**不問 AI**：prompt 裡那句話是「只能從案例清單裡選」，清單是空的就
# 沒有東西可選，問了也只會逼它回 UNKNOWN 或自己編一個。所以案例清單空著、而額外
# 資訊還有的時候，送出去的是只做「第一件事」的那份 prompt
# （PROMPT_TEMPLATE_EXTRACTS_ONLY），verdict 這一筆由程式填。兩份清單都空的時候
# 連 AI 都不呼叫。
#
# **「是什麼事」要寫在 root_cause 裡**，因為 make_note.py 預設只印
# root_cause 與 action 這兩行（case_name 與 evidence 預設關著）—— 只寫在
# case_name 裡的話，貼進票裡的那一段會變成兩行空話。
#
# action 刻意只寫「請人工檢視這份 log」，不叫人去補 Confluence：看票的人和維護
# 那幾頁的人常常不是同一個，而那一句對看票的人來說不是他能做的事。「要去補那
# 一頁」是維護的人要知道的事，而他看的是 NO_CASES_WHY 那一行警告（跑的時候印在
# stderr 上，話講得比這裡細）—— 不必再占掉貼進票裡的那兩行。
NO_CASES_CASE_ID = "NO-CASES"
NO_CASES_CASE = {
    "case_name": "找不到案例清單",
    "root_cause": "找不到案例清單，無法判定",
    "action": "請人工檢視這份 log",
}

# AI 那一通打不通（逾時、連不上、回來的形狀重問完還是不對）時，要不要照樣產出
# 報告。
#
#   True （預設）  照樣產出，判定那一筆寫 AI_FAILED_CASE，**回傳 0** —— 所以
#                  run_all.py 會往下跑完，04_note.txt 照樣寫得出來
#   False          回傳 1，什麼都不產出（舊行為）
#
# 為什麼預設照樣產出：log 裡有一整串**不用問 AI 就知道**的事 —— 整次過不過、跑
# 了多久、失敗在哪一段、device 那 7 格、pattern 是誰的哪一版。AI 只負責擷取額外
# 資訊與判案例這兩件事。那一通掛了就把前面那些一起丟掉並不划算，而使用者要的常
# 常正是那些。
#
# 代價講明白：**回 0 之後，從回傳值上看不出 AI 掛過**。看得出來的地方有三個 ——
# 04_note.txt 上那一筆判定、stderr 上那行 ERROR、以及報告 JSON 裡的 case_id。靠回
# 傳值判成敗的流程要留意這一點，不能接受就設成 False。
AI_FAIL_REPORT = True

AI_FAILED_CASE_ID = "AI-FAILED"
AI_FAILED_CASE = {
    "case_name": "AI 分析失敗",
    "root_cause": "AI 服務沒有回應，這次沒有判定案例，也沒有擷取額外資訊",
    "action": "請人工檢視這份 log",
}

MISSING_RULE_ON = ('如果某一條額外資訊在 log 裡一次都沒命中，仍要輸出一筆：item 是該條的項目名稱，'
                   'value 是空字串，conds 的給法是——該條的「輸出條件」裡有針對「沒命中」的條件成立時'
                   '放那些條件的編號，否則給 ["X"]。')
MISSING_RULE_OFF = "如果某一條額外資訊在 log 裡一次都沒命中，就不要為它輸出任何一筆。"

# verdict 的筆數規則，依 SINGLE_VERDICT 換。編號要和 PROMPT_TEMPLATE 裡的位置對上。
VERDICT_COUNT_RULE_SINGLE = (
    "1. 只能從「案例清單」裡選，不可以自己發明案例，也不要把不符合的硬湊進來。"
    "**verdict 只准回一筆**，挑最符合的那一個案例 —— 就算有好幾個案例的判定條件都成立，"
    "還是只回一筆，不要回兩筆、不要把兩個案例併成一筆、不要自己折衷挑一個清單外的。"
    "好幾個都成立時，以「案例清單」裡**先定義的**那一個為準（清單的順序就是優先順序）。"
    "回超過一筆會被擋下來、要求你重答。")
VERDICT_COUNT_RULE_MULTI = (
    "1. 只能從「案例清單」裡選，不可以自己發明案例。符合幾個案例就輸出幾筆，"
    "不要勉強只挑一個，也不要把不符合的硬湊進來。")

VERDICT_ORDER_RULE_SINGLE = "6. verdict 就那一筆，沒有排序的問題。"
VERDICT_ORDER_RULE_MULTI = "6. verdict 的排序：照各筆 evidence 在 log 裡出現的先後。"

# 判 main 的時候，prompt 裡放 log 的哪幾段。
#
#   ("main",)                    只有 main。預設 —— log 一大，整份送進去
#                                prompt 就跟著大，而判定本來就只看 main
#   ("front_info", "main")       再加前面那段欄位。額外資訊的規則指到
#                                DeviceName、ModelNumber、SHA 這種欄位時要它
#                                —— 那些行在 front_info，不在 main
#   ("front_info", "pre", "main", "post", "back_info")
#                                整份（這是以前的行為）
#
# 名字打錯不會悄悄少送：不是 pps_log_utils.SECTION_ORDER 裡的名字就直接失敗。
# 判 pre／post 時不看這個設定 —— 那兩段一向只送自己那一段。
MAIN_SECTIONS = ("main",)

# 判 main 時 prompt 送的不只 main 那一段時，要明講「判定只能用哪幾行」。
# 判 pre／post 時送的就只有那一段，所以不必（送什麼就是範圍）。
SECTION_RULE = """0. 這份 log 由 pre-process／main-process／post-process 三段組成，而這次要判定的是 **{name}** 那一段，也就是第 {first} 到 {last} 行。判定與 evidence 都只能出自那個範圍 —— 其他行只是給上面「擷取額外資訊」用的，不要拿來判定案例。
"""
# 送進去的就只有那一段時用這一句。講「其他行不要拿來判定」反而像在說還有別的
# 行可以看 —— 而 prompt 裡一行都沒有，那會讓 AI 去找它看不到的東西。
SECTION_RULE_ONLY = """0. 下面這份 log 只有 **{name}** 那一段（它在整份 log 裡是第 {first} 到 {last} 行）。判定與 evidence 都出自它。
"""

SECTION_RULE_NONE = ""

PROMPT_TEMPLATE = """你是一個 log 分析助手。請對下面這份 log 做兩件事：擷取額外資訊、判定所屬案例。

第一件事 —— 擷取額外資訊，結果放進 extracts：
「額外資訊清單」裡每一條都有「項目名稱」、「怎麼找」、「要取什麼」、「多筆處理」、「輸出」這幾個欄位，有些還有編了號的「輸出條件」，請嚴格照著做：
1. 先照「怎麼找」在 log 裡定位。
2. 再照「要取什麼」描述的起點與終點取值 —— 界線以那一條寫的為準，不要自己擴大或縮小範圍。
3. 取到的內容必須是 log 裡**真實存在**的原文，原樣保留大小寫（前後空白去掉），不要翻譯、不要改寫、不要自行補字或補單位。你回的值會被拿去跟 log 原文比對，比不到就算你答錯、會要求你重答。log 裡沒有的內容就不要回，寧可留空字串。一條規則的「要取什麼」說要取兩個以上的值時，value 改回字串陣列，依它講的順序放，每一段都會分開拿去跟 log 比對。
4. 「多筆處理」寫「只取第一個」的，命中幾次都只輸出一筆，取 log 裡第一次出現的那一個；寫「全部列出」的，命中幾次就輸出幾筆，依在 log 裡出現的順序。
5. **不要自己寫句子。** 句子由程式照規則裡的樣板組，你只要回「哪幾條成立」的編號，放進 conds 陣列：
   a. 該條有「輸出條件」時，**每一條都要判斷過**，把所有成立的編號都放進 conds，不要只回第一個、不要因為前面已經成立就跳過後面。條件可能是在講取到的值，也可能是在講整份 log 裡有沒有某個字串，兩種都要照字面判斷，不要自己加條件也不要自己放寬。
   b. 所有條件都不成立（或該條沒有「輸出條件」）時，conds 給 ["{cond_default}"] —— 句子就用該條「輸出」裡編號 {cond_default} 那一句。**不要因為沒有條件成立就不輸出這一筆，也不要挑一個最接近的編號湊上去，更不要自己改寫編號 {cond_default} 那一句。**
   c. 該條一次都沒命中，而且沒有任何針對「沒命中」的條件成立時，conds 給 ["{cond_missing}"]。
   d. "{cond_default}" 與 "{cond_missing}" 都只能單獨出現 —— 有任何一條編號成立時，就不要再放這兩個。conds 不可以是空陣列。
6. extracts 的每一筆是一個物件，只有這 {extract_count} 個鍵，不要多也不要少：
{extract_key_doc}
   其中 item 只能是這幾個名稱之一：{item_names}
7. extracts 的排序：照「額外資訊清單」的條目順序，同一條的多筆連在一起、依 log 出現順序。同一個取到的值不要拆成好幾筆 —— 多個條件成立就放在同一筆的 conds 裡，程式會自己展開成多句。
{missing_rule}
不要輸出清單裡沒有的項目，也不要自己推論 log 裡沒寫的事情。

第二件事 —— 判定所屬案例，結果放進 verdict：
{section_rule}{verdict_count_rule}
2. 同一個案例在 log 裡命中多次時，合併成一筆，evidence 放第一次命中的那一行。
3. verdict 的每一筆是一個物件，**只有這 {ai_verdict_count} 個鍵**，不要多也不要少：
{ai_verdict_key_doc}
   case_id 只能是這幾個編號之一：{case_ids}
4. **不要回案例名稱、根本原因、處理方式。** 那三項由程式自己照案例清單填，你回了也會被忽略，而且會被當成格式錯誤要求重答。你只要選對 case_id。
5. evidence 必須是 log 裡的完整一行，整行照抄（含時間戳），不要只回片段、不要把兩行拼在一起、不要改任何字。同樣會被拿去跟 log 比對。
{verdict_order_rule}
7. 如果沒有任何案例符合，verdict 就只輸出這一筆：{unknown_row}

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵，兩者的值都是物件陣列。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 額外資訊清單 ===
{extracts}

=== 案例清單 ===
{cases}

=== 輸出範例（形狀參考，內容請照這份 log 實際填） ===
{example}

{example_note}

=== 要分析的 log ===
{log}
"""

# 階段頁（Pre-process／Post-process）的規則集**只有案例清單** —— 那兩頁上沒有
# 「額外資訊」表，而額外資訊的規則寫在測項頁上、屬於 main。所以 prompt 只剩
# 「第二件事」。
#
# 寫成另一份完整的樣板，而不是把上面那一份拆成可組裝的區塊：樣板是人手改的，
# 拆成區塊之後「改了共用的那一段、順手改壞另一條路」的症狀只會在 pre／post
# 失敗的 log 上出現，不會在平常跑的那幾份上出現。兩份完整的樣板上下相鄰，
# 要比對措辭一眼看得出來。
PROMPT_TEMPLATE_CASES_ONLY = """你是一個 log 分析助手。下面這一段是一次測試的 {name} 階段（整份 log 的第 {first} 到 {last} 行）。請依「案例清單」判定它屬於哪一個案例。

{verdict_count_rule}
2. 同一個案例在這一段裡命中多次時，合併成一筆，evidence 放第一次命中的那一行。
3. verdict 的每一筆是一個物件，**只有這 {ai_verdict_count} 個鍵**，不要多也不要少：
{ai_verdict_key_doc}
   case_id 只能是這幾個編號之一：{case_ids}
4. **不要回案例名稱、根本原因、處理方式。** 那三項由程式自己照案例清單填，你回了也會被忽略，而且會被當成格式錯誤要求重答。你只要選對 case_id。
5. evidence 必須是下面那一段 log 裡的完整一行，整行照抄（含時間戳），不要只回片段、不要把兩行拼在一起、不要改任何字。它會被拿去跟原文比對，比不到就算你答錯、會要求你重答。
{verdict_order_rule}
7. 如果沒有任何案例符合，verdict 就只輸出這一筆：{unknown_row}

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵。**extracts 一律給空陣列 []** —— 這個階段沒有要擷取的額外資訊。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 案例清單 ===
{cases}

=== 輸出範例（形狀參考，內容請照這一段實際填） ===
{example}

=== 要分析的 {name} 段 ===
{log}
"""

# 案例清單是空的（Confluence 上那幾頁還沒寫案例）而額外資訊還有的時候用這一份：
# prompt 只剩「第一件事」。判定那一筆不問 AI，由程式填 NO_CASES_CASE。
#
# 為什麼不乾脆照原樣送：那樣「第二件事」會帶著一份空的案例清單和一句「case_id
# 只能是這幾個編號之一：UNKNOWN」，而 AI 面對空清單會自己編一個編號 —— 那會在
# _check_names_are_defined() 被擋下，變成重問到用完還是失敗，而訊息講的是
# 「case_id 不是已定義的案例編號」，離成因很遠。和 PROMPT_TEMPLATE_CASES_ONLY
# 同一個道理，只是反過來。
#
# 同樣寫成一份完整的樣板，不把 PROMPT_TEMPLATE 拆成可組裝的區塊 —— 三份完整的
# 樣板上下相鄰，要比對措辭一眼看得出來。
PROMPT_TEMPLATE_EXTRACTS_ONLY = """你是一個 log 分析助手。請對下面這份 log 做一件事：擷取額外資訊。

「額外資訊清單」裡每一條都有「項目名稱」、「怎麼找」、「要取什麼」、「多筆處理」、「輸出」這幾個欄位，有些還有編了號的「輸出條件」，請嚴格照著做：
1. 先照「怎麼找」在 log 裡定位。
2. 再照「要取什麼」描述的起點與終點取值 —— 界線以那一條寫的為準，不要自己擴大或縮小範圍。
3. 取到的內容必須是 log 裡**真實存在**的原文，原樣保留大小寫（前後空白去掉），不要翻譯、不要改寫、不要自行補字或補單位。你回的值會被拿去跟 log 原文比對，比不到就算你答錯、會要求你重答。log 裡沒有的內容就不要回，寧可留空字串。一條規則的「要取什麼」說要取兩個以上的值時，value 改回字串陣列，依它講的順序放，每一段都會分開拿去跟 log 比對。
4. 「多筆處理」寫「只取第一個」的，命中幾次都只輸出一筆，取 log 裡第一次出現的那一個；寫「全部列出」的，命中幾次就輸出幾筆，依在 log 裡出現的順序。
5. **不要自己寫句子。** 句子由程式照規則裡的樣板組，你只要回「哪幾條成立」的編號，放進 conds 陣列：
   a. 該條有「輸出條件」時，**每一條都要判斷過**，把所有成立的編號都放進 conds，不要只回第一個、不要因為前面已經成立就跳過後面。條件可能是在講取到的值，也可能是在講整份 log 裡有沒有某個字串，兩種都要照字面判斷，不要自己加條件也不要自己放寬。
   b. 所有條件都不成立（或該條沒有「輸出條件」）時，conds 給 ["{cond_default}"] —— 句子就用該條「輸出」裡編號 {cond_default} 那一句。**不要因為沒有條件成立就不輸出這一筆，也不要挑一個最接近的編號湊上去，更不要自己改寫編號 {cond_default} 那一句。**
   c. 該條一次都沒命中，而且沒有任何針對「沒命中」的條件成立時，conds 給 ["{cond_missing}"]。
   d. "{cond_default}" 與 "{cond_missing}" 都只能單獨出現 —— 有任何一條編號成立時，就不要再放這兩個。conds 不可以是空陣列。
6. extracts 的每一筆是一個物件，只有這 {extract_count} 個鍵，不要多也不要少：
{extract_key_doc}
   其中 item 只能是這幾個名稱之一：{item_names}
7. extracts 的排序：照「額外資訊清單」的條目順序，同一條的多筆連在一起、依 log 出現順序。同一個取到的值不要拆成好幾筆 —— 多個條件成立就放在同一筆的 conds 裡，程式會自己展開成多句。
{missing_rule}
不要輸出清單裡沒有的項目，也不要自己推論 log 裡沒寫的事情。

共同規則：
只輸出一個 JSON 物件，最外層只有 extracts 與 verdict 兩個鍵。**verdict 一律給空陣列 []** —— 這一次沒有案例清單可以對，判定那一半由程式自己填，你不用（也不可以）選案例。
前後不要加任何說明文字、不要加 markdown 圍欄。所有值都必須是字串，不要用 null 或數字。

=== 額外資訊清單 ===
{extracts}

=== 輸出範例（形狀參考，內容請照這份 log 實際填） ===
{example}

{example_note}

=== 要分析的 log ===
{log}
"""

# ===========================================================================
# 輸出範例。**由實際載入的規則組出來**（render_example()），不是寫死的一份。
#
# 寫死的那一份會列到這份規則集裡根本不存在的項目名稱，也會給某一條規則用不到
# 的條件編號 —— 例如清單裡只有三條、都沒有「輸出條件」，範例卻示範了一筆
# item 是「失敗的測項」、一筆 conds 是 ["1"]。範例和清單打架時 AI 照的是範例，
# 於是回來的 item 不在清單裡、conds 不是合法編號，被擋下、重問，重問用完就整
# 次失敗；就算沒失敗，看起來也像「AI 不照規則走」。組出來的範例永遠一致。
#
# 範例裡的值一律用佔位字串。寫成看起來像真值的字（"debug mode"）會被 AI 照抄
# 進 value，然後在「值必須出自 log」那一關被擋下 —— 同樣是一次沒必要的重問。
# ===========================================================================

# 「多筆處理」寫了這四個字的規則，範例給兩筆。
ALL_MATCHES_PHRASE = "全部列出"

EXAMPLE_VALUE = "（照抄 log 裡取到的原文）"
EXAMPLE_VALUE_MORE = "（同一條命中的下一個，照抄原文）"
EXAMPLE_EVIDENCE = "（log 裡的完整一行，整行照抄）"
EXAMPLE_EVIDENCE_SECTION = "（這一段裡的完整一行，整行照抄）"

# 範例每一筆的 conds 都寫編號 0（所有輸出條件都不成立）：那是最常見的情形，
# 也是最容易被 AI 自己改掉的那一種。範例只能示範一種，所以底下這一句把
# 「實際要照哪幾條成立來放」補完。
EXAMPLE_NOTE = ('範例裡每一筆的 conds 都寫成 ["%s"]，那只是「這一條的輸出條件'
                '一條都不成立」時的樣子 —— 實際上有哪幾條成立就放哪幾個編號，'
                '一條都不成立才給 ["%s"]。範例裡的值是佔位字串，請換成 log 裡'
                '真正取到的原文。')

# ===========================================================================
# summary：最後印在畫面上給人看的那一段字。
#
# 要改版面、改措辭、改要顯示哪些欄位，**只改下面這幾個字串就好**，
# render_summary() 不用動。大括號 {xxx} 是佔位字串，會被換成實際內容；
# 要印出大括號本身請寫成 {{ 與 }}。打錯佔位字串不會壞掉，錯誤訊息會指出
# 哪個樣板錯、可用的有哪些。
#
# 每個樣板可以用的佔位字串：
#
#   SUMMARY_TEMPLATE        {title} {log_name} {rules_source} {section}
#                           {notes} {extract_block} {extract_count}
#                           {verdict_count} {extracts} {verdict}
#   SUMMARY_EXTRACT_BLOCK   {extract_count} {extracts}
#   SUMMARY_SECTION         {name} {first} {last} {why}
#   SUMMARY_EXTRACT_LINE    {index} {item} {value} {text}
#   SUMMARY_VERDICT_BLOCK   {index} {case_id} {case_name} {root_cause}
#                           {action} {evidence}
#
# 不想顯示某一段，就把它從 SUMMARY_TEMPLATE 裡刪掉；佔位字串用不到不會報錯。
# ===========================================================================

SUMMARY_TITLE = "log 分析結果"

SUMMARY_TEMPLATE = """{title}（{log_name}）
規則來源：{rules_source}
測試結果：{test_result}
判定段落：{section}
{notes}{extract_block}
[判定案例] {verdict_count} 筆
{verdict}"""

# 額外資訊那一區。判 pre／post 時整區不出現 —— 那兩頁上沒有額外資訊表，印一個
# 「0 筆（無）」會讓人以為規則收漏了，而實際上那是設計。
SUMMARY_EXTRACT_BLOCK = """
[額外資訊] {extract_count} 筆
{extracts}
"""
SUMMARY_EXTRACT_BLOCK_NONE = ""

# 「判定段落」那一行印什麼。{name} 是段落名稱，{first}／{last} 是它在整份 log
# 裡的行號（從 1 開始的閉區間，和編輯器、grep -n 對得起來），{why} 是為什麼選
# 到它 —— 自動判斷選錯段落時，那句話是唯一看得出成因的地方。
SUMMARY_SECTION = "{name}（第 {first}–{last} 行，{why}）"

# 切不出段落時那一行印什麼（log 裡一個階段標記都找不到）。不印空白 —— 空白會被
# 讀成「沒有這個欄位」，而實際上是這份 log 的版面對不上。
SUMMARY_SECTION_NONE = "（沒有切段）"

# 「測試結果」那一行印什麼 —— log 自己講的整次判定（post 之後那個結果區塊）。
#
# 這一行放在「判定段落」上面是故意的：讀報告的人第一個想知道的是「這次過不
# 過」，而那是 log 直接講的事實；案例判定是推論，排在事實後面。
SUMMARY_TEST_RESULT = "{verdict}（執行 {duration}，{start_time} → {end_time}）"

# 找不到結果區塊時那一行印什麼。不印空白 —— 空白看起來像「通過」。
SUMMARY_TEST_RESULT_NONE = "（log 裡沒有結果區塊，看不到整次的判定）"

# 有判定但算不出時長（時間那一行的格式和 pps_log_utils.TIME_FORMAT 對不上）。
SUMMARY_TEST_RESULT_NO_TIME = "{verdict}（執行時間算不出來）"

# 有結果區塊、但判定那幾個字是空的時候，{verdict} 用這句。極少見（log 的結果區塊
# 在那裡，但 PASS／FAIL 那幾個字讀不出來），不印空白是同一個理由。
SUMMARY_TEST_RESULT_NO_VERDICT = "（找不到）"

# Confluence 上「測項說明」那一段。一份就印一份，沒有就整個區塊不出現 ——
# 空標題比沒標題更讓人以為漏了東西。
SUMMARY_NOTE_BLOCK = """
[測項說明]
{notes}
"""

SUMMARY_NOTE_INDENT = "  "

# 只有**兩份以上**的時候才標來源。一份的時候標了只是雜訊 —— 整份報告就是在講
# 那一個測項；兩份以上不標才是問題，因為「這段在講哪個測項」會沒有答案。
SUMMARY_NOTE_SOURCE = "  〔{path}〕"

# 額外資訊每一筆一行。想連原始取到的值一起看，改成：
#   "  {index}. {text}    （{item}：{value}）"
SUMMARY_EXTRACT_LINE = "  {index}. {text}"

# 一筆的句子自己帶了換行時（「輸出」那一格寫了 <換行>，見 LINE_BREAK_MARK），
# 第二行之後縮這麼多 —— 不縮的話第二行會貼在行首，在終端機上看起來像另一個區塊的
# 標頭。寬度對著 "  1. " 排。往別處貼的那一份（make_note.py）不受這個
# 影響，那邊的版面在那支的設定區。
SUMMARY_EXTRACT_INDENT = "     "

# 每個案例一個區塊。欄位不想全印就把那幾行刪掉。
SUMMARY_VERDICT_BLOCK = """  {index}. {case_id} {case_name}
     根本原因：{root_cause}
     處理方式：{action}
     判定依據：{evidence}"""

# 案例區塊之間用什麼隔開。
SUMMARY_VERDICT_SEPARATOR = "\n"

# 一筆都沒有時，那一段印什麼。
SUMMARY_EMPTY = "  （無）"

# 額外資訊沒找到時，{value} 要印什麼（{text} 不受影響，那是樣板組的）。
SUMMARY_EMPTY_VALUE = "（沒找到）"

# ===========================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))

from script_utils import ai_utils          # noqa: E402  （掛好路徑才 import）
from script_utils import logger            # noqa: E402
from script_utils import pps_log_utils     # noqa: E402


# ---------------------------------------------------------------------------
# 解析自己的區塊格式
#
# 解析的是我們自己寫的 "[標頭]" 與 "欄位：值"，不是 log 內容 —— log 的判斷一律
# 交給 AI。這裡只是讓程式和 AI 讀同一份文字，案例表與句子樣板不必另外維護。
# ---------------------------------------------------------------------------

_EXTRACT_HEADER = "[額外資訊 "
_CASE_HEADER = "[案例 "
_COND_HEADER = "輸出條件："
_OUTPUT_FIELD = "輸出："
_ITEM_FIELD = "項目名稱："
_MULTI_FIELD = "多筆處理："


def _split_numbered(line):
    """把 "3. 某某某" 切成 (3, "某某某")。不是這個形狀就回 (None, None)。"""
    head, sep, rest = line.partition(".")
    if sep and head.isdigit():
        return int(head), rest.strip()
    return None, None


def _pair_by_number(rule):
    """把條件清單與輸出清單按編號配起來，填進 conds 與 default。

    編號是人手維護的，所以這裡把能驗的都驗掉：0 的歸屬、連號、有條件沒句子、
    有句子沒條件、空句子。驗不了的只有一種 —— 編號擺錯位置（該配 1 卻寫成 2），
    那會得到一句格式完美但意思不對的話，只有人看得出來。
    """
    ident = rule["ident"]
    conditions = rule.pop("conditions")
    outputs = rule.pop("outputs")

    if 0 in conditions:
        raise ValueError("額外資訊 %s 的輸出條件不可以用編號 0，"
                         "0 是保留給「所有條件都不成立」的" % ident)

    numbers = sorted(conditions)
    if numbers != list(range(1, len(numbers) + 1)):
        raise ValueError("額外資訊 %s 的輸出條件編號要從 1 連號編到 %d，現在是：%s"
                         % (ident, len(numbers),
                            "、".join(str(number) for number in numbers)))

    if not outputs.get(0):
        raise ValueError("額外資訊 %s 的輸出少了編號 0（所有條件都不成立時用的那一句）；"
                         "沒有輸出條件的規則可以直接單行寫「輸出：<句子>」" % ident)

    missing = [number for number in numbers if not outputs.get(number)]
    if missing:
        raise ValueError("額外資訊 %s 的輸出少了編號 %s；"
                         "每一條輸出條件都要有一句同編號的輸出"
                         % (ident, "、".join(str(number) for number in missing)))

    extra = [number for number in sorted(outputs)
             if number != 0 and number not in conditions]
    if extra:
        raise ValueError("額外資訊 %s 的輸出有編號 %s，但沒有同編號的輸出條件"
                         % (ident, "、".join(str(number) for number in extra)))

    rule["conds"] = [{"condition": conditions[number],
                      "template": outputs[number]} for number in numbers]
    rule["default"] = outputs[0]


def _warn_old_break(rule):
    """「輸出」裡還留著舊的 \\n 就提醒一行。見 OLD_BREAK_HINT。

    只提醒、不改內容：那兩個字也可能真的就是要印出來的（Windows 路徑、C 的字
    串）。擋下來的話，一句本來印得出來的話會變成整次失敗。
    """
    if not OLD_BREAK_HINT:
        return
    texts = [rule["default"]] + [cond["template"] for cond in rule["conds"]]
    if any("\\n" in one for one in texts):
        logger.warn(OLD_BREAK_HINT % {"ident": rule["ident"],
                                      "mark": LINE_BREAK_MARK})


def _parse_extract_rules():
    """把 EXTRACTS 解析成 [{ident, item, conds, default}, ...]。

    「輸出條件」與「輸出」是兩份各自編號的清單，靠編號配對 —— 配對與檢查都在
    _pair_by_number()。conds 依編號 1..N 排好，所以 conds[N-1] 就是編號 N；
    default 是編號 0 那一句。
    """
    rules = []
    current = None
    section = None              # None／"conds"／"outputs"

    for raw in EXTRACTS.splitlines():
        line = raw.strip()

        if line.startswith(_EXTRACT_HEADER) and line.endswith("]"):
            current = {"ident": line[len(_EXTRACT_HEADER):-1].strip(),
                       "item": "", "multiple": "",
                       "conditions": {}, "outputs": {}}
            rules.append(current)
            section = None
            continue

        if current is None or not line:
            continue

        if line == _COND_HEADER:            # "輸出條件：" 底下是編號清單
            section = "conds"
            continue

        if line == _OUTPUT_FIELD:           # "輸出：" 單獨一行，底下是編號清單
            section = "outputs"
            continue

        if section is not None:
            number, text = _split_numbered(line)
            if number is not None:
                bucket = (current["conditions"] if section == "conds"
                          else current["outputs"])
                if number in bucket:
                    raise ValueError(
                        "額外資訊 %s 的%s有重複的編號 %d"
                        % (current["ident"],
                           "輸出條件" if section == "conds" else "輸出", number))
                if not text:
                    raise ValueError(
                        "額外資訊 %s 的%s編號 %d 後面沒有內容"
                        % (current["ident"],
                           "輸出條件" if section == "conds" else "輸出", number))
                bucket[number] = text
                continue
            # 清單裡冒出不帶編號的行 —— 當成清單結束，回去當一般欄位處理。
            section = None

        if line.startswith(_ITEM_FIELD):
            current["item"] = line[len(_ITEM_FIELD):].strip()
        elif line.startswith(_MULTI_FIELD):
            # 只有輸出範例用得到（「全部列出」的規則要示範兩筆）。這一欄的
            # 內容本身是給 AI 看的，照原樣送出去；除了這一件事，程式不讀它。
            current["multiple"] = line[len(_MULTI_FIELD):].strip()
        elif line.startswith(_OUTPUT_FIELD):
            # 單行寫法 "輸出：<句子>"，等於編號 0。
            current["outputs"][0] = line[len(_OUTPUT_FIELD):].strip()

    for rule in rules:
        if not rule["item"]:
            raise ValueError("額外資訊 %s 沒有「項目名稱」" % rule["ident"])
        _pair_by_number(rule)
        _warn_old_break(rule)

    items = [rule["item"] for rule in rules]
    duplicated = [name for name in items if items.count(name) > 1]
    if duplicated:
        raise ValueError("項目名稱重複：%s" % "、".join(sorted(set(duplicated))))
    if not rules and EXTRACTS.strip():
        # EXTRACTS **本身是空的**時候不算錯：階段頁（Pre-process／Post-process）
        # 上只有案例清單，沒有額外資訊表，所以那條路上一條規則都沒有是正常的。
        # 有內容卻一條都沒解析到才是格式壞了，而那個要大聲報 —— 不報的話，
        # 症狀是 AI 收到一份空清單然後自己發明項目名稱。
        raise ValueError("EXTRACTS 裡一條規則都沒解析到，檢查區塊格式")

    return rules


def _parse_case_table():
    """從 CASES 解析出 {case_id: {case_name, root_cause, action}}。"""
    table = {}
    fields = None
    case_id = None

    for raw in CASES.splitlines():
        line = raw.strip()
        if line.startswith(_CASE_HEADER) and line.endswith("]"):
            case_id = line[len(_CASE_HEADER):-1].strip()
            if case_id in table:
                raise ValueError("案例編號重複：%s" % case_id)
            fields = {}
            table[case_id] = fields
            continue
        if fields is None or "：" not in line:
            continue
        key, _, value = line.partition("：")
        fields.setdefault(key.strip(), value.strip())

    result = {}
    for case_id, fields in table.items():
        missing = [name for name in ("案例名稱", "根本原因", "處理方式")
                   if name not in fields]
        if missing:
            raise ValueError("案例 %s 缺少欄位：%s" % (case_id, "、".join(missing)))
        result[case_id] = {
            "case_name": fields["案例名稱"],
            "root_cause": fields["根本原因"],
            "action": fields["處理方式"],
        }

    if not result and not NO_CASES_WHY:
        # NO_CASES_WHY 有值時，空的是**已知而且允許**的：Confluence 上那份清單
        # 還沒寫，上游（_phase_cases() 或 rules_text_from_json()）已經把理由記
        # 下來了。這裡還拋的話，那個理由永遠傳不出去，使用者看到的會是「檢查
        # 區塊格式」—— 指向一個根本沒有問題的地方。
        raise ValueError("CASES 裡一個案例都沒解析到，檢查區塊格式")
    return result


# ---------------------------------------------------------------------------
# JSON → 規則文字
#
# 組出來的文字就是現行規則（EXTRACTS／CASES）本身 —— 這一支唯一的規則來源。
# 格式見上面「規則文字的格式」那一節；解析、檢查與樣板查找都走同一套程式碼，
# 所以 Confluence 上的規則享有和那份格式說明一樣的把關。欄位對照見檔頭。
# ---------------------------------------------------------------------------

# JSON 的鍵 → 規則文字的欄位名稱。順序就是寫出來的順序。
_EXTRACT_FIELD_ORDER = (
    ("item", "項目名稱"),
    ("how", "怎麼找"),
    ("what", "要取什麼"),
    ("multiple", "多筆處理"),
)
_CASE_FIELD_ORDER = (
    ("name", "案例名稱"),
    ("match", "判定條件"),
    ("root_cause", "根本原因"),
    ("action", "處理方式"),
)


def _one_line(value):
    """欄位值收成一行。

    規則文字是一行一欄位的格式，值裡有換行會被當成下一個欄位（或直接被忽略），
    所以在組字串的時候就收掉 —— 比解析時才發現好查。
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return " ".join(value.split())


def _extract_block(rule, where):
    """一條額外資訊 → "[額外資訊 K-001] …" 區塊。"""
    ident = _one_line(rule.get("id")) or "?"
    lines = ["[額外資訊 %s]" % ident]

    for key, label in _EXTRACT_FIELD_ORDER:
        value = _one_line(rule.get(key))
        if not value and key != "item":
            # 項目名稱缺了下面的解析會擋；其餘三欄缺了只是 AI 少了線索，
            # 不該整批失敗，但要讓人看得到。
            logger.warn("%s 的 %s 沒有「%s」" % (where, ident, label))
            continue
        lines.append("%s：%s" % (label, value))

    conds = rule.get("conds") or []
    default = _one_line(rule.get("default_output"))

    if not conds:
        # 沒有條件：單行寫法，等於編號 0。
        lines.append("%s%s" % (_OUTPUT_FIELD, default))
        return "\n".join(lines)

    lines.append(_COND_HEADER)
    for number, cond in enumerate(conds, start=1):
        lines.append("%d. %s" % (number, _one_line(cond.get("condition"))))

    lines.append(_OUTPUT_FIELD)
    lines.append("%s. %s" % (COND_DEFAULT, default))
    for number, cond in enumerate(conds, start=1):
        lines.append("%d. %s" % (number, _one_line(cond.get("output"))))

    return "\n".join(lines)


def _case_block(case):
    """一個案例 → "[案例 CASE-001] …" 區塊。"""
    lines = ["[案例 %s]" % (_one_line(case.get("id")) or "?")]
    for key, label in _CASE_FIELD_ORDER:
        lines.append("%s：%s" % (label, _one_line(case.get(key))))
    return "\n".join(lines)


def _phase_cases(data, where, phase):
    """規則 JSON 的 phase_cases.<phase>。形狀不對就拋例外，**空的照回**。

    空的**不退回 cases**：那會拿 main 的案例去判 pre，得到一個看起來正常的
    錯答案（案例編號是真的、句子是真的，只是那一份清單根本不是在講這個階段）。

    但空的也**不失敗**：Confluence 上那一頁可能還沒寫，而為了缺一份清單就讓
    整次分析跑不動，連帶把判定段落、整次的判定、執行時間、device／pattern 那
    十幾格欄位一起丟掉，不划算。所以這裡回空清單，把「為什麼空的」記在
    NO_CASES_WHY 上，由呼叫端在報告上寫明「找不到案例清單」（見
    NO_CASES_CASE）。

    形狀不對（沒有 phase_cases、不是物件、不是陣列）仍然拋例外：那不是「那一頁
    還沒寫」，是這份 JSON 不能用。
    """
    global NO_CASES_WHY

    page = PHASE_PAGE_NAMES.get(phase, phase)

    buckets = data.get("phase_cases")
    if buckets is None:
        raise ValueError(
            "%s 裡沒有 phase_cases —— 這份規則 JSON 是舊版的收集腳本產的，"
            "重跑一次 %s 就有了" % (where, COLLECTOR))
    if not isinstance(buckets, dict):
        raise ValueError("%s 的 phase_cases 不是物件，而是 %s"
                         % (where, type(buckets).__name__))

    cases = buckets.get(phase)
    if cases is None:
        # 鍵不在和空陣列當同一件事處理：收集腳本在那一頁什麼都沒收到時，兩種
        # 都寫得出來，而使用者看到的現象是一樣的（那一頁還沒寫）。
        cases = []
    if not isinstance(cases, list):
        raise ValueError("%s 的 phase_cases.%s 不是陣列，而是 %s"
                         % (where, phase, type(cases).__name__))

    if not cases:
        NO_CASES_WHY = (
            "%s 的 phase_cases.%s 一個案例都沒有 —— Confluence 上的「%s」那一頁"
            "還沒寫，或是寫了但表格的標頭對不上（收集腳本會在那一頁印提醒）"
            % (where, phase, page))

    return cases


def rules_text_from_json(data, where, phase=""):
    """規則 JSON → (EXTRACTS 文字, CASES 文字, 測項說明)。

    順序原樣保留 —— cases 的順序就是優先順序。

    phase 給 "pre" 或 "post" 時，案例改讀 phase_cases.<phase>，而額外資訊
    **一條都不讀**：那兩頁上沒有「額外資訊」表，額外資訊的規則寫在測項頁上、
    屬於 main。所以這條路上「一條額外資訊都沒有」是正常的，不是收漏了。

    **清單是空的一律不算錯**，哪一份都一樣：把理由記在 NO_CASES_WHY／
    NO_EXTRACTS_WHY 上，有的那一半照問照出，缺的那一半在報告上寫明（案例寫
    NO_CASES_CASE，額外資訊那一區整區不出現）。兩份都空的時候連 AI 都不呼叫，
    報告就只剩 log 自己講的那些事實 —— 判定段落、整次的判定、執行時間、
    device／pattern 那十幾格欄位。那些照樣有用，所以也不失敗。
    """
    global NO_CASES_WHY, NO_EXTRACTS_WHY

    if not isinstance(data, dict):
        raise ValueError("%s 的最外層不是物件，而是 %s"
                         % (where, type(data).__name__))

    if phase:
        extracts = []
        cases = _phase_cases(data, where, phase)
    else:
        extracts = data.get("extracts")
        cases = data.get("cases")
        for name, rows in (("extracts", extracts), ("cases", cases)):
            if not isinstance(rows, list):
                raise ValueError("%s 的 %s 不是陣列，而是 %s"
                                 % (where, name, type(rows).__name__))
        if not extracts:
            NO_EXTRACTS_WHY = (
                "%s 的 extracts 一條額外資訊都沒有 —— 路徑上那幾層頁面都沒有"
                "「額外資訊」那一張表，或是有表但標頭對不上（收集腳本會在那一頁"
                "印提醒）" % where)
        if not cases:
            NO_CASES_WHY = (
                "%s 的 cases 一個案例都沒有 —— 路徑上那幾層頁面都沒有「案例清單」"
                "那一張表，或是有表但標頭對不上（收集腳本會在那一頁印提醒）"
                % where)

    # 測項說明：只為了印在最後的報告上，不進 prompt、不參與任何判定，所以沒有
    # 就是沒有，不算錯 —— 中間層的頁面本來就不會寫它。
    notes = data.get("notes")
    if not isinstance(notes, list):
        notes = []

    texts = []
    for one in notes:
        if not isinstance(one, dict):
            continue
        text = one.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        source = one.get("source")
        path = ""
        if isinstance(source, dict) and isinstance(source.get("path"), str):
            path = source["path"]
        texts.append({"text": text.strip(), "path": path})

    return ("\n\n".join(_extract_block(rule, where) for rule in extracts),
            "\n\n".join(_case_block(case) for case in cases),
            texts)


# ---------------------------------------------------------------------------
# 規則的來源：JSON，讀不到就失敗
# ---------------------------------------------------------------------------

EXTRACTS = ""
CASES = ""
EXTRACT_RULES = []
RULE_BY_ITEM = {}
ITEM_NAMES = []
CASE_TABLE = {}

# 案例清單是空的時候，為什麼空的。空字串表示沒這回事。
#
# 由 _phase_cases()／rules_text_from_json() 填，load_rules() 每次重置。不是錯誤，
# 而是一個要寫進報告的事實 —— 分析照跑，報告上那一筆判定寫 NO_CASES_CASE。
NO_CASES_WHY = ""

# 額外資訊清單是空的時候，為什麼空的。同樣不是錯誤。
#
# 判 pre／post 時那一份本來就是空的（那兩頁上沒有額外資訊表），所以**只有判
# main 時才填** —— 每一次都填的話，stderr 上會多一句在講一件設計好的事。
# 報告那一區整區不出現（SUMMARY_EXTRACT_BLOCK_NONE 是空字串）。
NO_EXTRACTS_WHY = ""

RULES_SOURCE = ""          # summary 與 stderr 都會印，免得悄悄用了舊規則
NOTES = []                 # Confluence 上「測項說明」那一段，只印在報告上

# 這次判定的是哪一段，以及為什麼是那一段。報告與 03_report.json 都會印 —— 自動
# 判斷挑錯段落時，那句「為什麼」是唯一看得出成因的地方。
SECTION = ""               # "pre"／"main"／"post"，空的表示沒有切段
SECTION_WHY = ""
SECTION_RANGE = (0, 0)     # 在整份 log 裡的行號，從 1 開始的閉區間

# log 是從哪來的：直接讀檔時是空字串，--log-json 時是那份 JSON 的路徑。
# 報告 JSON 會記下來 —— 兩步跑的時候，「這份報告是配哪一份 log JSON 出來的」
# 從報告上看不出來的話，追起來只能靠時間戳猜。
LOG_JSON_SOURCE = ""

# log 自己講的整次判定（doc["test_result"]）。空 dict 表示還沒切段。
# 報告與 03_report.json 都會印 —— 它是 log 直接講的事實，和案例判定（推論）
# 分開列，讀報告的人才分得出哪一個是哪一個。
TEST_RESULT = {}


def apply_rules(extracts_text, cases_text, source, notes=None):
    """把一組規則文字設成現行規則，並重算所有衍生的東西。

    解析失敗就原樣往外拋，由呼叫端決定怎麼收場 —— 這個函式不做那個決定。
    """
    global EXTRACTS, CASES, EXTRACT_RULES, RULE_BY_ITEM, ITEM_NAMES
    global CASE_TABLE, RULES_SOURCE, NOTES

    EXTRACTS, CASES = extracts_text, cases_text
    NOTES = list(notes or ())
    EXTRACT_RULES = _parse_extract_rules()
    RULE_BY_ITEM = {rule["item"]: rule for rule in EXTRACT_RULES}
    ITEM_NAMES = [rule["item"] for rule in EXTRACT_RULES]
    CASE_TABLE = _parse_case_table()
    RULES_SOURCE = source


def load_rules(path, phase=""):
    """讀規則 JSON 並套用。讀不到、壞掉、沒有規則，都直接失敗。

    沒有退路是刻意的：這個檔案裡沒有任何一條額外資訊或案例，判斷依據只能來自
    Confluence。少了那一份就不該有報告 —— 拿別的規則頂上去照樣會出一份排版正常
    的報告，而錯的是裡面每一句話。

    phase 是 SECTION_PHASES 給的那個值：空字串用 cases，"pre"／"post" 用
    phase_cases 的對應桶子。
    """
    full = path if os.path.isabs(path) else os.path.join(_HERE, path)

    global NO_CASES_WHY, NO_EXTRACTS_WHY
    # 每次重置：這一支在同一個行程裡只載一次規則，但測試會連著呼叫好幾次，
    # 而上一次留下來的理由會讓下一次的報告寫上一份清單的事。
    NO_CASES_WHY = ""
    NO_EXTRACTS_WHY = ""

    try:
        with open(full, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        extracts_text, cases_text, notes = rules_text_from_json(data, full, phase)
        apply_rules(extracts_text, cases_text, full, notes)
    except (IOError, OSError) as exc:
        why = "讀不到 %s（%s）" % (full, exc.strerror or exc)
    except ValueError as exc:
        # json.JSONDecodeError 也是 ValueError，和規則本身的錯一起接。
        why = "%s 的內容有問題：%s" % (full, exc)
    else:
        return

    if phase:
        raise SystemExit(
            "規則載入失敗：%s\n（判定的是 %s 段，而那一段的案例清單只能來自 "
            "Confluence 上的「%s」那一頁）"
            % (why, phase, PHASE_PAGE_NAMES.get(phase, phase)))

    raise SystemExit(
        "規則載入失敗：%s\n（額外資訊與案例只能來自 Confluence，這個腳本裡沒有"
        "可以頂上去的 —— 先用 --paths 收一份，或把 RULES_JSON 指到已經收好的"
        "那一份）" % why)


def collect_rules(paths):
    """叫 COLLECTOR 去 Confluence 收規則，覆寫 RULES_JSON。回它的回傳值。

    走子行程而不是 import 那支來用，有兩個理由：

      * 它的失敗訊息值錢 —— 路徑走不到時會列出「那一層有哪些頁面」，404 時會列
        出四種成因。import 進來自己接例外的話，這些得重寫一遍，然後慢慢飄掉。
      * 它的回傳值已經分三級（0 正常／1 有格式問題但照產／2 什麼都沒產），
        正好是這裡要的判斷依據。

    stdout／stderr 都直接繼承，所以收集過程會即時顯示，和單獨執行收集腳本一樣。
    """
    script = os.path.join(_HERE, COLLECTOR)
    if not os.path.isfile(script):
        raise SystemExit("找不到收集腳本：%s（設定區的 COLLECTOR）" % script)

    out = RULES_JSON if os.path.isabs(RULES_JSON) else os.path.join(_HERE, RULES_JSON)

    # sys.executable 而不是 "python"：在 venv 或 py launcher 下，"python" 不保證
    # 是現在跑著的這一個。
    command = [sys.executable, script] + list(paths) + ["-o", out]

    logger.info("收集規則 : %s" % " ".join(command[1:]))
    logger.info("=" * 60)
    code = subprocess.call(command)
    logger.info("=" * 60)
    return code, out


if __name__ != "__main__":
    # 被 import 當模組用的話，照設定區那一份先載起來，維持原本的行為。
    # 直接跑的時候改由 main() 決定 —— 要先去 Confluence 收的話，這裡就載早了，
    # 會先噴一次「讀不到 02_rules.json」的訊息，而那個檔案一秒後就被產出來。
    #
    # 這裡**不讓它把行程帶走**：import 失敗的話，呼叫端連「要先收規則」這句話
    # 都來不及說。規則就留空（EXTRACTS／CASES 是空字串），由呼叫端自己決定要
    # 收一份還是直接 load_rules() 讓它喊。
    #
    # 走 DEBUG 而不是 INFO：單一檔版把這一支當模組 exec，所以這一段會跑到，
    # 而真正要給人看的那一句是 main() 裡 load_rules() 喊出來的那一句 —— 兩句
    # 一樣的話，看起來像同一個錯誤報了兩次。
    try:
        load_rules(RULES_JSON)
    except SystemExit as exc:
        logger.debug("還沒有規則可以載入：%s" % exc)


def allowed_conds(rule):
    """某條規則的 conds 裡可以出現的編號。"""
    values = [COND_DEFAULT]
    values += [str(index + 1) for index in range(len(rule["conds"]))]
    if REPORT_MISSING:
        values.append(COND_MISSING)
    return values


# ---------------------------------------------------------------------------
# log 的段落：切段、挑出要判定的那一段
#
# 切段本身一行都不在這裡 —— 那是 script_utils/pps_log_utils.py 的事。這一節只
# 做兩個決定：哪一段算失敗、要判哪一段。
# ---------------------------------------------------------------------------

PHASE_BY_SECTION = dict(SECTION_PHASES)
SECTION_NAMES = [name for name, _phase in SECTION_PHASES]


def stage_markers():
    """錯誤訊息裡要列的階段標記 —— 從 pps_log_utils 的名字拿，不寫死。

    原本這裡數的是「邊界用的分隔線有幾條」，那個數字跟著版面 4、5、4 地變，
    最後變成 0 —— 分隔線**不再是邊界**了，邊界全部是階段標記。數字只出現在
    一句錯誤訊息裡，沒有人會因為訊息裡的數字不對而發現它過期，所以這裡不留
    數字，改成把標記本身列出來。

    照 MARKER_NAMES 的順序取，拿不到的就跳過：那個模組改名時，訊息會少列一個
    標記，但不會因為一句錯誤訊息而炸掉整支。
    """
    names = ("MARKER_START_TEST", "MARKER_RUN_PATTERN", "MARKER_EXIT_TEST")
    found = [getattr(pps_log_utils, name, "") for name in names]
    return [one for one in found if one]


def separator_phrase():
    """錯誤訊息裡那句分隔線扮什麼角色。

    分隔線不決定任何區段的邊界了，只有 post 之後那個結果區塊是靠它夾出來的。
    留著這個函式是因為訊息裡還是該提它一句 —— 看的人會先去數等號。
    """
    return "%d 個 '='；不是邊界，只有 post 之後的結果區塊靠它夾出來" % len(
        getattr(pps_log_utils, "SEPARATOR", "=" * 72))


def split_log(text, path=""):
    """切段。回 pps_log_utils 的整份文件，含每一段的原始行。

    吃**文字**而不是路徑（那個模組兩種入口都有）：log 原文在這支裡還要拿去驗
    AI 回的值，讀兩次的話「切段看到的」和「驗證比對的」有可能不是同一份位元組
    —— 症狀會是「evidence 明明在 log 裡卻說找不到」，而那看起來像把關寫錯了。

    include_lines=True 是必要的：要把其中一段單獨送進 prompt，也要拿那一段的
    行去數 level。預設不給原始行（main 動輒上千行）。
    """
    return pps_log_utils.parse_text(text, path=path, include_lines=True)


# 不屬於任何區段的那些行，在重建出來的 log 原文裡填什麼。
#
# 帶著行號：報告或 AI 的回答指到這一行時，看的人才對得起來。寫成一句話而
# 不是空字串 —— 空行會讓人以為 log 裡本來就是空的。
GAP_PLACEHOLDER = "[第 %d 行：不屬於任何區段，這份 JSON 沒有帶它的原文]"


def log_text_from_doc(doc, where):
    """把 sections 裡每一段的原始行照行號併回 log 原文。

    回來的文字結尾沒有換行（splitlines() 的結果再 join 回去），而原檔可能有一個
    —— 那不影響任何一步：prompt 貼的是行、比對走的也是 splitlines()，差的只有
    診斷那一行印的字元數。

    照行號填而不是照 SECTION_ORDER 串接：串接要先假設「五段剛好不重疊地鋪滿
    整個檔案」，而那**不是**真的 —— 每一段自己去找自己的開始標記，所以段落之
    間可以有行誰都不屬於（pps_log_utils 把那些行放進 doc["gaps"]）。假設鋪滿
    的症狀是行號整體位移 —— 之後每一條守門都會說「evidence 不在範圍裡」，而
    那看起來像 AI 答錯。照行號填的話，每一行都待在它原本的行號上。

    那些不屬於任何區段的行**原文沒有被帶過來** —— gaps 只有行號，沒有 text。
    所以它們填的是一行佔位字串（GAP_PLACEHOLDER）：行號因此全部正確，而 AI
    看到的是「這一行沒帶過來」這個事實，不是一行憑空生出來的 log。
    編不出來的 log 比少一行的 log 難查得多。

    真正的修法在 pps_log_utils 那邊：gaps 跟著 include_lines 一起帶 text。
    那個檔案由 log-info 那條線維護，這裡先把洞標出來。
    """
    count = doc["source"].get("line_count") or 0
    if not count:
        raise ValueError("%s 的 source.line_count 是 0 —— 這份 JSON 沒有內容"
                         % where)

    slots = [None] * count
    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"].get(name) or {}
        span = section.get("lines")
        if not span:
            continue

        lines = section.get("text")
        if lines is None:
            raise ValueError(
                "%s 的 %s 段沒有 text —— 這份 JSON 是 `show_log.py --json` 產的，"
                "少了 `--text`。\n"
                "沒有原文就組不出 prompt，也沒辦法把 AI 的回答拿去跟 log 比對，"
                "所以不能只靠行號跑。\n"
                "重跑一次：show_log.py <log> --json --text" % (where, name))

        first, last = span
        if last - first + 1 != len(lines):
            raise ValueError(
                "%s 的 %s 段行號說有 %d 行，text 卻有 %d 行 —— 這兩個對不上，"
                "整份的行號都不能信"
                % (where, name, last - first + 1, len(lines)))

        for offset, line in enumerate(lines):
            index = first - 1 + offset
            if index < 0 or index >= count:
                raise ValueError(
                    "%s 的 %s 段指到第 %d 行，但整份只有 %d 行"
                    % (where, name, index + 1, count))
            slots[index] = line

    holes = [number + 1 for number, line in enumerate(slots) if line is None]
    if holes:
        # 這些行在 log 裡真的存在，只是不屬於任何區段。填佔位字串並講一聲 ——
        # 直接報錯的話，一份好端端的 log（pre 判定 FAIL、main 整段沒跑）會
        # 整條流程跑不動；靜靜跳過的話，後面每一行的行號都會差。
        shown = "、".join(str(one) for one in holes[:10])
        logger.warn("%s 第 %s%s 行不屬於任何區段，--text 沒有帶它們的原文；"
                    "那幾行以佔位字串代替，行號不受影響。"
                    % (where, shown, " 等" if len(holes) > 10 else ""))
        logger.warn("要那幾行的原文，改走一步的路：make_report.py <log>（直接讀 log 檔）。")
        for number in holes:
            slots[number - 1] = GAP_PLACEHOLDER % number

    return "\n".join(slots)


def load_log_doc(path):
    """讀 show_log.py --json --text 產的 log JSON，回 (doc, log 原文, log 的路徑)。

    log 的路徑取自 JSON 裡的 source.path，只用在報告上顯示 —— **不會**回頭去
    讀那個檔案。整份 JSON 自足是這條路的重點：產 JSON 和跑分析可以不在同一台
    機器、不在同一個時間，而中間那個檔案被改了也不會讓兩邊看到不同的內容。
    """
    where = os.path.basename(path)

    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            doc = json.load(handle)
    except (IOError, OSError) as exc:
        raise SystemExit("讀不到 log JSON %s（%s）"
                         % (path, getattr(exc, "strerror", exc)))
    except ValueError as exc:
        raise SystemExit("log JSON 解析不了（%s）：%s" % (path, exc))

    if not isinstance(doc, dict):
        raise SystemExit("%s 最外層不是物件（是 %s）—— --log-json 吃的是 "
                         "show_log.py --json --text 的輸出"
                         % (where, type(doc).__name__))

    # --facts 產的那一份形狀不一樣（扁平的摘要），而它也有 sections，所以不特別
    # 認的話會卡在「少了 source」這種離成因很遠的訊息上。
    # fail_scan 是這個鍵的舊名字（那時候判斷是自己掃 log 的 ERR 行）。兩個都
    # 認：手邊的 --facts 檔案可能是改名前產的，而「餵錯檔案」要擋得住。
    if ("decision" in doc or "fail_scan" in doc
            or ("verdict" in doc and "source" not in doc)):
        raise SystemExit(
            "%s 看起來是 `make_report.py --facts` 產的摘要，不是 --log-json "
            "吃的那一份。\n"
            "--facts 是給別人接的輸出；要餵回來分析請用："
            "show_log.py <log> --json --text" % where)

    missing = [key for key in LOG_JSON_REQUIRED if key not in doc]
    if missing:
        raise SystemExit(
            "%s 少了 %s —— --log-json 吃的是 show_log.py --json --text 的輸出"
            % (where, "、".join(missing)))

    version = doc.get("schema_version")
    if version != pps_log_utils.SCHEMA_VERSION:
        line = ("%s 的 schema_version 是 %r，這支腳本配的 pps_log_utils 是 %r"
                % (where, version, pps_log_utils.SCHEMA_VERSION))
        if STRICT_LOG_JSON_VERSION:
            raise SystemExit(line + "\n（設定區的 STRICT_LOG_JSON_VERSION 設成 "
                                    "False 就只警告不擋）")
        logger.warn(line + "：照跑，但某一段讀不到的話先想這件事。")

    try:
        log_text = log_text_from_doc(doc, where)
    except ValueError as exc:
        raise SystemExit("%s" % exc)

    # sections 的鍵要齊。齊不齊比值對不對重要 —— 後面每一處都直接
    # doc["sections"][name]，少一個就是 KeyError，而那只會丟 traceback。
    for name in pps_log_utils.SECTION_ORDER:
        if name not in doc["sections"]:
            raise SystemExit("%s 的 sections 少了 %s 這一段" % (where, name))

    return doc, log_text, doc["source"].get("path") or where


def section_verdict(doc, name):
    """那一段自己的判定，直接讀 JSON。回 "PASS"、"FAIL"，或讀不到時 ""。

    讀不到有三種：這一份 JSON 是舊版面產的（那時候還沒有這個鍵）、這一段斷在
    半路（結束標記還沒印出來）、或者後綴是個沒看過的字。三種都回 ""，由呼叫端
    退回備案 —— 把沒看過的字猜成 PASS 或 FAIL 都會得到一個看起來正常的錯答案。
    """
    section = doc["sections"].get(name) or {}
    verdict = (section.get("verdict") or "").strip().upper()
    if verdict in (SECTION_VERDICT_PASS, SECTION_VERDICT_FAIL):
        return verdict
    return ""


def section_failed(doc, name):
    """那一段算不算失敗。回 (True/False, 為什麼)。

    **只看 JSON，不碰 log 原文。** 兩種算失敗：

      1. sections.<段>.verdict 是 "FAIL"。那是 log 框架直接講的。
      2. truncated_at 指著這一段。那一段沒印出結束標記，所以沒有判定可讀，
         但那次執行確實沒跑完。

    verdict 是 "PASS" 就是沒失敗，**到此為止** —— 不再去 log 裡找別的跡象。
    重試成功的那一段裡有 ERR 行，但 log 自己說它過了，再掃一次只會把判定帶
    到錯的段落。

    整段沒跑到（present 為 False）一律**不算這一段失敗**：pre 判定 FAIL 時
    不會有 main，而失敗的是 pre，不是那個根本沒開始的 main。

    判定讀不到而且 log 也沒斷在這一段，這裡回 (False, "") —— 那不代表它過了，
    代表**判不出來**。那種段落由 unreadable_sections() 收集，pick_section()
    看到就停下來，不會默默跳過它去判下一段。
    """
    section = doc["sections"][name]
    if not section["present"]:
        return False, ""

    if section_verdict(doc, name) == SECTION_VERDICT_FAIL:
        return True, "log 說這一段 %s" % SECTION_VERDICT_FAIL

    if doc["truncated_at"] == name:
        return True, "log 在這一段中斷，沒找到它的結束標記"

    return False, ""


def unreadable_sections(doc):
    """判不出來的段落，回 [(段落, 為什麼讀不到)]。

    「判不出來」是：這一段有跑到、log 也沒斷在這裡（所以結束標記該印出來才
    對），但 verdict 不是 PASS 也不是 FAIL。

    和「沒失敗」分開表達，是因為它們在 JSON 上長得一樣（都不是 FAIL），而
    當成沒失敗處理的話，一份判不出來的 log 會安靜地拿預設的 main 去判。
    """
    unreadable = []
    for name in SECTION_NAMES:
        section = doc["sections"][name]
        if not section["present"] or doc["truncated_at"] == name:
            continue
        if section_verdict(doc, name):
            continue
        raw = (section.get("verdict") or "").strip()
        if raw:
            why = "判定寫的是「%s」，不是 %s 也不是 %s" % (
                raw, SECTION_VERDICT_PASS, SECTION_VERDICT_FAIL)
        elif "verdict" in section:
            why = "verdict 是空的（結束標記沒帶 %s／%s 後綴？）" % (
                SECTION_VERDICT_PASS, SECTION_VERDICT_FAIL)
        else:
            why = "這份 JSON 沒有 verdict 這個鍵（舊版的 show_log.py 產的）"
        unreadable.append((name, why))
    return unreadable


def default_reason(doc):
    """三段都沒失敗時，那一句「為什麼判預設的那一段」。"""
    return "每一段的判定都不是 %s，照預設判 %s" % (SECTION_VERDICT_FAIL,
                                                  SECTION_DEFAULT)


def pick_section(doc, wanted=""):
    """決定要判定哪一段。回 (段落名稱, 為什麼)。

    --phase 指定了就照指定的；沒指定就照 SECTION_PHASES 的順序（pre → main →
    post）找第一個失敗的段落，都沒失敗就是 SECTION_DEFAULT。

    「失敗」只看 JSON 裡那一段自己的判定（見 section_failed()）。碰到判不出來
    的段落就停下來報錯，不跳過它 —— 理由在底下那段註解裡。

    挑段落的規則寫在這裡而不是 main() 裡，是為了讓它驗得了 —— main() 要連
    AI，這個函式只吃一份切好的文件。
    """
    if wanted:
        if wanted not in PHASE_BY_SECTION:
            raise SystemExit("--phase 只能是 %s，給的是「%s」"
                             % ("、".join(SECTION_NAMES), wanted))
        if not doc["sections"][wanted]["present"]:
            # 這一段不在，成因有兩種，給的話要給對的那一個：整段沒跑到
            # （pre 判定 FAIL 就不會有 main，log 其實是完整的），或是檔案
            # 真的斷在前面。講錯的話，使用者會去找一份好 log 的毛病。
            if wanted in (doc.get("skipped_sections") or []):
                raise SystemExit(
                    "這份 log 裡沒有 %s 這一段 —— 它整段沒跑到（log 是完整的）。\n"
                    "最可能的成因是前一段判定 FAIL，所以這一步根本沒開始。\n"
                    "（五段的行號範圍與各段判定可以用 tools/show_log.py 看）"
                    % wanted)
            raise SystemExit(
                "這份 log 裡沒有 %s 這一段 —— log 在 %s 就中斷了。\n"
                "（五段的行號範圍可以用 tools/show_log.py 看）"
                % (wanted, doc["truncated_at"] or "?"))
        return wanted, "--phase 指定"

    # 照 pre → main → post 的順序。碰到一段**判不出來**的就停下來 —— 跳過它
    # 去看下一段的話，萬一它其實是失敗的那一段，報告會拿後面那一段的案例清單
    # 去判，而那份報告看起來完全正常。寧可要一句話講清楚的錯誤。
    for name in SECTION_NAMES:
        failed, why = section_failed(doc, name)
        if failed:
            return name, why

        blocked = dict(unreadable_sections(doc)).get(name)
        if blocked:
            raise SystemExit(
                "%s 這一段判不出來：%s\n"
                "判斷哪一段失敗只看 JSON 裡各段自己的判定（sections.%s.verdict），"
                "不掃 log 原文，所以讀不到就不猜。\n"
                "可以做的三件事：\n"
                "  1. 這份 JSON 重產一次：show_log.py <log> --json --text\n"
                "     （舊版的 show_log.py 還沒有這個鍵）\n"
                "  2. 看一下那一段的結束標記長怎樣："
                "show_log.py <log> --markers\n"
                "  3. 真的要分析就手動指定：--phase %s"
                % (name, blocked, name, name))

    if not doc["sections"][SECTION_DEFAULT]["present"]:
        # 一個階段都切不出來。最常見的成因不是「log 跑到一半掛了」，而是
        # 「這份檔案不是 PPS 的 log」或「邊界字串和寫死的那一個不完全相同」
        # —— 多一個空白、少一個點、`=` 不是 72 個，肉眼看一行 log 看不出來。
        # 所以這裡不默默把整份當成 main（那會拿測項的案例去判一份不知道是什麼
        # 的檔案，而結果看起來正常），而是講清楚少了什麼。
        if doc["truncated_at"] == pps_log_utils.SECTION_ORDER[0]:
            raise SystemExit(
                "這份 log 裡找不到階段邊界 —— 連第一段都沒切出來，所以 %s 一段"
                "都沒有。\n"
                "期望的邊界是這幾個階段標記：%s，而且要一字不差、區分大小寫"
                "（每一個還有一個加上 Pass 或 Fail 的結束標記）。\n"
                "分隔線（%s）。\n"
                "（tools/show_log.py <log> --markers 會印出檔案裡長得像邊界的每"
                "一行，並指出差在哪裡）"
                % ("／".join(SECTION_NAMES),
                   "、".join("「%s」" % one for one in stage_markers()),
                   separator_phrase()))

        raise SystemExit(
            "三段的判定都不是 %s，但預設要判的 %s 段不在這份 log 裡"
            "（log 在 %s 中斷）—— 用 --phase 指定要判哪一段"
            % (SECTION_VERDICT_FAIL, SECTION_DEFAULT,
               doc["truncated_at"] or "?"))

    return SECTION_DEFAULT, default_reason(doc)


def failed_sections(doc):
    """哪幾段失敗，回 [(段落, 原因)]。判斷的規則見 section_failed()。

    pick_section() 只回第一個，這裡回全部 —— 和整份的判定對照時，要分
    「一段都沒失敗」和「失敗的不只一段」，而前者才是值得警告的那一種。
    """
    failed = []
    for name in SECTION_NAMES:
        is_failed, why = section_failed(doc, name)
        if is_failed:
            failed.append((name, why))
    return failed


def verdict_of(doc):
    """log 自己講的整次判定，回 ("PASS"／"FAIL"／...，有沒有找到結果區塊)。"""
    result = doc.get("test_result") or {}
    return result.get("verdict", ""), bool(result.get("present"))


def section_text(doc, name):
    """某一段的原文（含時間戳的完整行），回字串；沒有那一段回空字串。

    和 section_lines() 的差別只有「不回行號」—— 那一支是給判定用的（行號要
    進 prompt 與守門），這一支是給 --facts 用的。
    """
    section = doc["sections"].get(name) or {}
    return "\n".join(section.get("text") or ())


def sections_text(doc, names):
    """那幾段的原文，照 log 裡的順序接起來。

    照 SECTION_ORDER 的順序而不是 names 的順序：設定裡怎麼寫都好，送進 AI 的
    順序要和 log 裡一樣 —— 倒過來的 log 讀起來像另一份 log。
    """
    parts = [section_text(doc, one) for one in pps_log_utils.SECTION_ORDER
             if one in names]
    return "\n".join(one for one in parts if one)


def collect_facts(doc, log_path):
    """把一份 log 裡「我們需要的內容」整理成可直接序列化的 dict。

    一份 log 讀一次就全部拿到，不用為了「這次要判定」才解析一遍 —— 所以這一支
    不碰規則、不挑段落、不呼叫 AI，連 log 沒有階段邊界也照吐（那時候 sections
    會是空的，而那正是你想看的東西）。

    欄位分三種來源，JSON 裡也分開放，混在一起的話接手的人分不出哪一個是 log
    直接講的、哪一個是這支腳本推的：

      verdict／duration／info   **log 自己講的**，由 pps_log_utils 解析。
      sections                  切段的結果，同樣來自 pps_log_utils。
      sections.<段>.verdict     **log 自己講的**那一段的判定，挑段落靠的是它。
      decision                  挑段落的結果：哪幾段失敗、哪幾段判不出來。
                                原本這個鍵叫 fail_scan，因為那時候是這一支
                                自己掃 log 的 ERR 行；現在判斷只讀 JSON，再
                                叫 scan 會講錯它在做什麼。舊的鍵名還收（見
                                load_log_doc 的形狀檢查），但不再產出。
    """
    result = doc.get("test_result") or {}
    info = doc.get("info") or {}

    # dict 的插入順序就是輸出順序（Python 3.7 起保證），所以這裡的順序
    # 等於 SECTION_ORDER，JSON 讀起來和 log 的順序一致。
    sections = {}
    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]
        sections[name] = {
            "present":    section["present"],
            "complete":   section["complete"],
            "lines":      section.get("lines"),
            "line_count": section["line_count"],
            "entry_count": section.get("entry_count"),
            # 這一段自己的判定，來自階段標記的 Pass / Fail 後綴 —— log 框架
            # 直接講的，而 decision 是這一支照它算出來的結論 —— 兩回事，
            # 所以分開放。沒有判定的段落是空字串。
            "verdict":    section.get("verdict", ""),
            "text":       section_text(doc, name),
        }
        # post 底下的小區域原樣帶過去（exit_test / create_server_result 的
        # 判定、Pattern Result 的值、Copy Result 的資料夾與檔名）。只有 post
        # 有，所以缺鍵就不放 —— 放一個空的會讓人以為別的段落也該有。
        if section.get("regions"):
            sections[name]["regions"] = section["regions"]

    return {
        "schema_version": doc.get("schema_version"),
        "log": log_path,
        "line_count": doc["source"]["line_count"],
        "truncated_at": doc["truncated_at"],
        # --- log 自己講的整次判定 ---
        "verdict": result.get("verdict", ""),
        "verdict_text": result.get("verdict_text", ""),
        # 布林的 passed 另外給一個：接手的程式不必知道 PASS_VERDICTS 有哪些
        # 字，才不會各自寫一份 == "PASS" 而遲早和這裡分岔。
        # 找不到結果區塊時是 None，不是 False —— 「沒看到判定」和「沒過」
        # 是兩件事，用 False 表示前者會讓每一份切斷的 log 都變成失敗。
        "passed": (result.get("verdict", "") in PASS_VERDICTS
                   if result.get("present") else None),
        "duration": result.get("duration", ""),
        "duration_seconds": result.get("duration_seconds"),
        "start_time": result.get("start_time", ""),
        "end_time": result.get("end_time", ""),
        "result_block_lines": result.get("lines"),
        # --- 欄位。只收列在 FACTS_INFO_GROUPS 裡的那幾組 ---
        "info": dict((group, info.get(group, {}))
                     for group in FACTS_INFO_GROUPS),
        # --- 五段，含原文 ---
        "sections": sections,
        # 整段沒跑到的段落（pre 判定 FAIL 就不會有 main）。和 truncated_at
        # 分開放：那一份 log 是完整的，只是少了一段。
        "skipped_sections": doc.get("skipped_sections") or [],
        # 不屬於任何區段的那些行。只有行號，沒有原文 —— 帶過來是為了讓
        # 「那幾行去哪了」答得出來，不然它們會從 sections 裡安靜地消失。
        "gaps": doc.get("gaps") or [],
        # --- 挑段落的結果 ---
        "decision": {
            # 判斷的依據，寫死在 JSON 上給接手的程式看：這一支不碰 log 原文。
            "source": "sections.<section>.verdict + truncated_at",
            "failed": dict(failed_sections(doc)),
            # 判不出來的段落（有跑到、沒斷在那裡，但 verdict 不是 PASS／FAIL）。
            # 和 failed 分開放：空的 failed 配上非空的 unreadable 不是「都過了」。
            "unreadable": dict(unreadable_sections(doc)),
        },
    }


def print_test_result(doc):
    """把 log 自己講的判定印在診斷那幾行裡。

    和 tools/show_log.py 的「測試結果」那一段看到的是同一份資料，排版壓成兩行
    —— 這裡是診斷，要看完整的就跑那一支。
    """
    result = doc.get("test_result") or {}

    if not result.get("present"):
        logger.info("測試結果 : （找不到結果區塊：post 之後沒有 [Test Pass ] / "
                    "[Test Fail ]，或它上下沒有分隔線夾住）")
        return

    when = ""
    if result.get("start_time"):
        when = "，%s → %s" % (result["start_time"], result["end_time"])
    logger.info("測試結果 : %s（第 %s 行，執行 %s%s）"
                % (result.get("verdict_text") or "（找不到判定）",
                   "%d - %d" % tuple(result["lines"]) if result.get("lines") else "?",
                   result.get("duration") or "算不出來",
                   when))

    if result.get("pattern_name") or result.get("pattern_category"):
        logger.info("  pattern  : %s（%s）"
                    % (result.get("pattern_name") or "（拆不出來）",
                       result.get("pattern_category") or "?"))


def warn_verdict_mismatch(doc):
    """整份的判定和挑段落的結果對不上時，警告一句。

    只警告，不改挑段落的結果 —— 兩邊問的是不同的問題（「這次測試過不過」與
    「哪一段壞的」），見設定區的 WARN_ON_VERDICT_MISMATCH。
    """
    if not WARN_ON_VERDICT_MISMATCH:
        return

    verdict, present = verdict_of(doc)
    if not present or not verdict:
        return

    failed = failed_sections(doc)

    if verdict in PASS_VERDICTS and failed:
        logger.warn("log 說整份 %s，但 %s 是失敗的（%s）—— 判定照那一段走。"
                    % (verdict,
                       "／".join(name for name, _why in failed),
                       "；".join(why for _name, why in failed)))
    elif verdict not in PASS_VERDICTS and not failed:
        # 整份 FAIL 而三段的判定都不是 FAIL：失敗的跡象連 log 自己的階段判定
        # 都沒表達出來。判不出來的段落在 pick_section() 就擋掉了，所以走到這裡
        # 的情況是三段都明確說了不是 FAIL —— 那是 log 自己前後不一致。
        logger.warn("log 說整份 %s，但 %s 三段的判定都不是 %s —— "
                    "log 自己前後不一致，案例會拿 %s 去判。"
                    % (verdict, "／".join(SECTION_NAMES), SECTION_VERDICT_FAIL,
                       SECTION_DEFAULT))


def section_lines(doc, name):
    """那一段的原文與行號範圍，回 (文字, 起, 迄)。

    一行都沒有的段落（結束標記就落在它的第一行）lines 是 None，所以不能直接
    解包 —— 那種段落回 (「」, 0, 0)，呼叫端照「沒有內容」處理。
    """
    section = doc["sections"][name]
    span = section.get("lines")
    if not span:
        return "", 0, 0
    return "\n".join(section.get("text") or ()), span[0], span[1]


def print_sections(doc, chosen="", why=""):
    """印出五段的行號範圍，以及這次挑中哪一段。

    版面刻意和 tools/show_log.py 的摘要接近 —— 兩邊看到的是同一份切割，排版也
    一樣的話，拿兩邊的輸出互相核對才不用重新讀一次。
    """
    # 「整段沒跑到」和「檔案斷在這裡」要分開講：pre 判定 FAIL 的 log 沒有
    # main，但它是完整的。混成一句的話，一份好端端的 log 會被說成壞的。
    skipped = doc.get("skipped_sections") or []
    if doc["truncated_at"] is not None:
        state = "在 %s 中斷" % doc["truncated_at"]
        if skipped:
            state += "；另外 %s 整段沒跑到" % "、".join(skipped)
    elif skipped:
        state = "完整，但 %s 整段沒跑到" % "、".join(skipped)
    else:
        state = "五段完整"
    logger.info("切段     : %s" % state)

    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]
        span = section.get("lines")

        if not section["present"]:
            where = "-"
        elif not span:
            where = "（空）"
        else:
            where = "%d - %d%s" % (span[0], span[1],
                                   "" if section["complete"] else " *")

        mark = "  ←判定" if name == chosen else ""
        logger.info("  %-11s %-12s %5d 行%s" % (name, where,
                                                section["line_count"], mark))

    if chosen:
        logger.info("判定段落 : %s（%s）" % (chosen, why))


# ---------------------------------------------------------------------------
# prompt：規則文字裡的輸出條件要帶編號，所以不能直接貼原文
# ---------------------------------------------------------------------------

def render_extracts():
    """把 EXTRACTS 重新排版成 prompt 用的版本。

    編號是寫在規則裡的，所以條列的行原樣送出去，這裡只在兩個清單的標頭上補一句
    說明 —— AI 看到的編號就是 allowed_conds() 算出來的那些。
    """
    lines = []

    for raw in EXTRACTS.strip().splitlines():
        line = raw.rstrip()
        stripped = line.strip()

        if stripped == _COND_HEADER:
            lines.append("輸出條件（每一條都要判斷，成立的編號全部放進 conds）：")
            continue

        if stripped == _OUTPUT_FIELD:
            lines.append("輸出（編號和上面的輸出條件對應；上面那些條件**一條都"
                         "不成立**時用編號 %s 那一句，conds 給 [\"%s\"]）："
                         % (COND_DEFAULT, COND_DEFAULT))
            continue

        if stripped.startswith(_OUTPUT_FIELD):
            lines.append("輸出（這一條沒有輸出條件，所以 conds 一律給 [\"%s\"]，"
                         "句子就是這一句）：%s"
                         % (COND_DEFAULT, stripped[len(_OUTPUT_FIELD):].strip()))
            continue

        lines.append(line)

    return "\n".join(lines)


def _example_parts(rule):
    """這一條規則的「要取什麼」要取幾個值 —— 看它的句子樣板用到第幾段。

    樣板裡出現 <取到的內容2>（或 <區段2>）就是要兩段，value 在範例裡就要寫成
    陣列。單值規則的樣板只會有不帶序號的那個佔位字串，所以回一段。
    """
    templates = [rule["default"]] + [cond["template"] for cond in rule["conds"]]

    def uses(number):
        marks = (VALUE_PLACEHOLDER_INDEXED % number,
                 SECTION_PLACEHOLDER_INDEXED % number)
        return any(mark in one for one in templates for mark in marks)

    count = 1
    while uses(count + 1):
        count += 1
    return count


def _example_rows():
    """範例的 extracts：一條規則一筆，conds 一律編號 0。

    「全部列出」的規則給兩筆（item 相同、value 不同），因為那是它唯一特別的
    地方；一筆的範例看不出「同一條可以有好幾筆」。
    """
    rows = []
    for rule in EXTRACT_RULES:
        count = _example_parts(rule)
        value = ([EXAMPLE_VALUE] * count) if count > 1 else EXAMPLE_VALUE
        row = {"item": rule["item"], "value": value, "conds": [COND_DEFAULT]}
        rows.append(row)
        if ALL_MATCHES_PHRASE in rule.get("multiple", ""):
            more = dict(row)
            more["value"] = (([EXAMPLE_VALUE_MORE] * count) if count > 1
                             else EXAMPLE_VALUE_MORE)
            rows.append(more)
    return rows


def _example_json(rows, case_id, evidence):
    """把範例排成每一筆一行的 JSON —— 縮排版的話，一份範例就幾十行。

    case_id 給 None 表示 verdict 是空陣列（案例清單是空的那一條路）。
    """
    body = ",\n".join("    " + json.dumps(
        {key: row[key] for key in AI_EXTRACT_KEYS}, ensure_ascii=False)
        for row in rows)
    extracts = ('[\n%s\n  ]' % body) if rows else "[]"
    if case_id is None:
        verdict = "[]"
    else:
        verdict = '[\n    %s\n  ]' % json.dumps(
            {"case_id": case_id, "evidence": evidence}, ensure_ascii=False)
    return '{\n  "extracts": %s,\n  "verdict": %s\n}' % (extracts, verdict)


def _example_case_id():
    """範例的 case_id：合法編號裡的第一個（和 prompt 裡那一行列的順序相同）。

    寫死的話，判 post 的時候範例會給 PRE-001，而那一次的合法編號只有
    POST-xxx —— AI 照著範例填就被擋下、重問。
    """
    return sorted(CASE_TABLE)[0] if CASE_TABLE else UNKNOWN_CASE_ID


def render_example():
    """PROMPT_TEMPLATE 用的範例：一條規則一筆。"""
    return _example_json(_example_rows(), _example_case_id(), EXAMPLE_EVIDENCE)


def render_example_cases_only():
    """PROMPT_TEMPLATE_CASES_ONLY 用的範例。

    extracts 是空陣列 —— 範例裡放一筆的話，AI 會照著填一筆回來，然後在
    _check_names_are_defined() 被擋下（那個階段一個項目名稱都沒定義），變成
    一次沒有必要的重問。
    """
    return _example_json([], _example_case_id(), EXAMPLE_EVIDENCE_SECTION)


def render_example_extracts_only():
    """PROMPT_TEMPLATE_EXTRACTS_ONLY 用的範例。

    verdict 是空陣列 —— 範例裡放一筆的話，AI 會照著填一筆回來，然後在
    _check_verdict_count() 被擋下（這一次一個案例編號都沒定義），變成一次沒有
    必要的重問。和 render_example_cases_only() 反過來。
    """
    return _example_json(_example_rows(), None, "")


def _key_doc(schema):
    return "\n".join(
        '   - "%s"（%s）：%s' % (key, label, note)
        for key, label, note in schema
    )


def build_prompt(log_text, name="", first=0, last=0, whole=False):
    """組 prompt。name／first／last 是這次要判定的段落與它的行號範圍。

    whole＝送進去的是整份 log（不只那一段），那一句規則要換成「判定只能用
    哪幾行」的版本。

    三份樣板依現行規則集挑：

      兩份清單都有            PROMPT_TEMPLATE（兩件事）
      一條額外資訊都沒有      PROMPT_TEMPLATE_CASES_ONLY（階段頁只有案例清單）
      一個案例都沒有          PROMPT_TEMPLATE_EXTRACTS_ONLY（那幾頁還沒寫案例）

    照原樣送出去的話，空的那一半會帶著一份空清單和一句「只能是這幾個之一：」
    （後面什麼都沒有），而 AI 面對空清單會自己發明一個 —— 那會在
    _check_names_are_defined()／_check_verdict_count() 被擋下，變成重問到用完
    還是失敗，而錯誤訊息講的是「item 不是已定義的項目名稱」這種話，離成因很遠。
    """
    unknown_row = {"case_id": UNKNOWN_CASE_ID, "evidence": ""}

    common = dict(
        ai_verdict_count=len(AI_VERDICT_SCHEMA),
        ai_verdict_key_doc=_key_doc(AI_VERDICT_SCHEMA),
        case_ids="、".join(sorted(CASE_TABLE) + [UNKNOWN_CASE_ID]),
        verdict_count_rule=(VERDICT_COUNT_RULE_SINGLE if SINGLE_VERDICT
                            else VERDICT_COUNT_RULE_MULTI),
        verdict_order_rule=(VERDICT_ORDER_RULE_SINGLE if SINGLE_VERDICT
                            else VERDICT_ORDER_RULE_MULTI),
        unknown_row=json.dumps(unknown_row, ensure_ascii=False),
        cases=CASES.strip(),
        log=log_text.strip(),
        name=name,
        first=first,
        last=last,
    )

    if not EXTRACT_RULES:
        return _fill(PROMPT_TEMPLATE_CASES_ONLY, "PROMPT_TEMPLATE_CASES_ONLY",
                     example=render_example_cases_only(), **common)

    if not CASE_TABLE:
        return _fill(
            PROMPT_TEMPLATE_EXTRACTS_ONLY, "PROMPT_TEMPLATE_EXTRACTS_ONLY",
            cond_default=COND_DEFAULT,
            cond_missing=COND_MISSING,
            extract_count=len(AI_EXTRACT_SCHEMA),
            extract_key_doc=_key_doc(AI_EXTRACT_SCHEMA),
            item_names="、".join(ITEM_NAMES),
            missing_rule=MISSING_RULE_ON if REPORT_MISSING else MISSING_RULE_OFF,
            extracts=render_extracts(),
            example=render_example_extracts_only(),
            example_note=EXAMPLE_NOTE % (COND_DEFAULT, COND_DEFAULT),
            **common)

    section_rule = SECTION_RULE_NONE
    if name and first:
        template, where = ((SECTION_RULE, "SECTION_RULE") if whole
                           else (SECTION_RULE_ONLY, "SECTION_RULE_ONLY"))
        section_rule = _fill(template, where,
                             name=name, first=first, last=last)

    return _fill(
        PROMPT_TEMPLATE, "PROMPT_TEMPLATE",
        cond_default=COND_DEFAULT,
        cond_missing=COND_MISSING,
        extract_count=len(AI_EXTRACT_SCHEMA),
        extract_key_doc=_key_doc(AI_EXTRACT_SCHEMA),
        item_names="、".join(ITEM_NAMES),
        missing_rule=MISSING_RULE_ON if REPORT_MISSING else MISSING_RULE_OFF,
        section_rule=section_rule,
        extracts=render_extracts(),
        example=render_example(),
        example_note=EXAMPLE_NOTE % (COND_DEFAULT, COND_DEFAULT),
        **common)


# ---------------------------------------------------------------------------
# 形狀檢查
# ---------------------------------------------------------------------------

def _check_objects(rows, keys, key):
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
            value = row[name]
            # conds 是陣列，裡面允許 AI 回數字 —— 只為了少一次沒必要的重問，
            # 組句子前會統一轉成字串。
            if name == "conds":
                if not isinstance(value, list):
                    raise ValueError(
                        "%s 第 %d 筆的 conds 不是陣列，而是 %s；就算只有一條成立"
                        "也要放成陣列" % (key, index + 1, type(value).__name__))
                if not value:
                    raise ValueError(
                        "%s 第 %d 筆的 conds 是空陣列；所有條件都不成立時請給 [\"%s\"]"
                        % (key, index + 1, COND_DEFAULT))
                for item in value:
                    if isinstance(item, bool) or not isinstance(item, (str, int)):
                        raise ValueError(
                            "%s 第 %d 筆的 conds 裡有一個不是字串的編號：%r"
                            % (key, index + 1, item))
                continue
            # value 可以是字串，也可以是字串陣列（要取兩個以上值的規則）。
            # 陣列裡允許數字，組句子前會統一轉成字串。
            if name == "value" and isinstance(value, list):
                if not value:
                    raise ValueError(
                        "%s 第 %d 筆的 value 是空陣列；該條沒命中請給空字串"
                        % (key, index + 1))
                for part in value:
                    if isinstance(part, bool) or not isinstance(part, (str, int, float)):
                        raise ValueError(
                            "%s 第 %d 筆的 value 陣列裡有一段不是字串：%r"
                            % (key, index + 1, part))
                continue
            if not isinstance(value, str):
                raise ValueError("%s 第 %d 筆的 %s 不是字串，而是 %s"
                                 % (key, index + 1, name, type(value).__name__))


# ---------------------------------------------------------------------------
# 值的來源檢查：值必須出自 log
# ---------------------------------------------------------------------------

def _collapse(text):
    return " ".join(text.split())


def _in_log(value, log_text):
    if value in log_text:
        return True
    if COLLAPSE_WHITESPACE_WHEN_CHECKING:
        return _collapse(value) in _collapse(log_text)
    return False


def _is_log_line(value, log_lines):
    if value.strip() in log_lines:
        return True
    if COLLAPSE_WHITESPACE_WHEN_CHECKING:
        collapsed = _collapse(value)
        return any(_collapse(line) == collapsed for line in log_lines)
    return False


def _line_numbers_of(value, log_lines):
    """這一行在 log 裡的所有行號（從 1 開始）。重複的行就回好幾個。"""
    wanted = value.strip()
    collapsed = _collapse(wanted)

    numbers = []
    for number, line in enumerate(log_lines, 1):
        if line.strip() == wanted:
            numbers.append(number)
        elif COLLAPSE_WHITESPACE_WHEN_CHECKING and _collapse(line) == collapsed:
            numbers.append(number)
    return numbers


def _check_evidence_in_section(data, log_lines, first, last):
    """verdict 的 evidence 必須落在這次判定的那一段裡。

    「evidence 是不是 log 裡的完整一行」已經由 _check_values_come_from_log()
    驗過了，這一條驗的是**哪一行**。整份 log 都送進 prompt 的時候（設定區的
    MAIN_SECTIONS 給全部），「拿 post 的某一行來判定 main」是驗得出來的 ——
    而不驗就看不出來：案例編號是真的、句子通順、依據也真的是 log 裡的一行。
    只送那一段時呼叫端會關掉這一關（first／last 給 0），因為 prompt 裡每一行
    本來就都在範圍內。

    同一行文字在 log 裡出現好幾次時，只要**有一次**落在範圍內就算過。log 裡
    重複的行（"Close device"）本來就分不出 AI 指的是哪一次，判成錯會在正常的
    log 上誤擋。
    """
    for index, row in enumerate(data["verdict"]):
        evidence = row["evidence"]
        if not evidence:
            continue

        numbers = _line_numbers_of(evidence, log_lines)
        if not numbers:
            # 不在 log 裡的 evidence 由 CHECK_EVIDENCE_IS_LINE 負責報，它的
            # 訊息也比這裡的清楚。這裡不重複報一次。
            continue

        if any(first <= number <= last for number in numbers):
            continue

        raise ValueError(
            "verdict 第 %d 筆（%s）的 evidence 是 log 的第 %s 行，不在這次要"
            "判定的第 %d 到 %d 行裡 —— 判定只能用那一段：「%s」"
            % (index + 1, row["case_id"],
               "、".join(str(one) for one in numbers), first, last,
               evidence[:60]))


def _check_values_come_from_log(data, log_text):
    log_lines = [line.strip() for line in log_text.splitlines() if line.strip()]

    if CHECK_VALUE_IN_LOG:
        for index, row in enumerate(data["extracts"]):
            # 陣列的每一段都要各自出自 log —— 接好的字串不會出現在 log 裡，
            # 所以不能拿接好的去比。
            for part in _value_parts(row["value"]):
                if part and not _in_log(part, log_text):
                    raise ValueError(
                        "extracts 第 %d 筆（%s）的 value「%s」在 log 裡找不到，"
                        "不要回 log 裡沒有的內容"
                        % (index + 1, row["item"], part))

    if CHECK_EVIDENCE_IS_LINE:
        for index, row in enumerate(data["verdict"]):
            evidence = row["evidence"]
            if evidence and not _is_log_line(evidence, log_lines):
                raise ValueError(
                    "verdict 第 %d 筆（%s）的 evidence 不是 log 裡的完整一行："
                    "「%s」" % (index + 1, row["case_id"], evidence[:60]))


# ---------------------------------------------------------------------------
# 案例欄位：由程式查表填入，不由 AI 回
# ---------------------------------------------------------------------------

def _check_verdict_count(data):
    """SINGLE_VERDICT 開著時，verdict 只能有一筆。

    這是**程式**在守這條線，不是只在 prompt 裡拜託 AI —— 回兩筆就擋下、觸發重問。
    程式守不了的是「挑得對不對」：好幾個案例都成立時它有沒有照清單順序挑先定義的
    那一個，那是語意，驗不了。
    """
    rows = data["verdict"]

    if not CASE_TABLE:
        # 案例清單是空的：prompt 要它 verdict 給 []（判定那一筆由程式填）。
        # 自己編一個回來就擋下、重問 —— 不擋的話那個編號會在 _fill_case() 裡
        # 變成 KeyError，而那是個看不出成因的 traceback。
        if rows:
            raise ValueError(
                "這一次沒有案例清單可以對，verdict 應該給空陣列 []，"
                "但回了 %d 筆（%s）"
                % (len(rows), "、".join(row["case_id"] for row in rows)))
        return

    if not SINGLE_VERDICT:
        return

    if len(rows) != 1:
        found = "、".join(row["case_id"] for row in rows) or "一筆都沒有"
        raise ValueError(
            "verdict 回了 %d 筆（%s），但這份設定只接受一筆 —— "
            "好幾個案例都成立時，挑「案例清單」裡先定義的那一個，只回一筆"
            % (len(rows), found))


def _check_names_are_defined(data):
    if CHECK_ITEM_NAME:
        for index, row in enumerate(data["extracts"]):
            if row["item"] not in RULE_BY_ITEM:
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
# 句子組裝：由程式用樣板組，AI 只回編號
# ---------------------------------------------------------------------------

def _value_parts(value):
    """把 AI 回的 value 正規化成「各段字串」的清單。

    單值規則回字串，就是一段；多值規則回陣列，就是幾段。數字也接受，統一轉字串。
    """
    if isinstance(value, list):
        return [part if isinstance(part, str) else str(part) for part in value]
    return [value if isinstance(value, str) else str(value)]


def _break_lines(template):
    """樣板裡的 <換行> 換成真的換行。見 LINE_BREAK_MARK。"""
    if not LINE_BREAK_MARK:
        return template
    return template.replace(LINE_BREAK_MARK, "\n")


def _fenced(part):
    """一段區段 → 圍在程式碼框裡的三行以上。"""
    return "%s\n%s\n%s" % (CODE_FENCE_OPEN, part, CODE_FENCE_CLOSE)


def _render_text(template, parts):
    """把樣板裡的佔位字串換成取到的值。

    先換帶序號的（<取到的內容1>、<取到的內容2>…），再換不帶序號的那個 ——
    不帶序號的一律等於第一段，單值規則因此和改之前完全一樣。<區段N> 同一套規
    則，只是換進去的那一段會被圍在程式碼框裡。

    <換行> 在**換值之前**先換成換行：這樣換的只有樣板。取到的值裡剛好也有這四
    個字的話照原樣留著 —— 值是 log 裡的原文，不該被樣板的記號改掉。
    """
    text = _break_lines(template)
    for number, part in enumerate(parts, start=1):
        text = text.replace(SECTION_PLACEHOLDER_INDEXED % number, _fenced(part))
        text = text.replace(VALUE_PLACEHOLDER_INDEXED % number, part)
    first = parts[0] if parts else ""
    text = text.replace(SECTION_PLACEHOLDER, _fenced(first) if first else "")
    return text.replace(VALUE_PLACEHOLDER, first)


def _template_for(rule, cond):
    if cond == COND_MISSING:
        return MISSING_TEMPLATE.replace("<項目名稱>", rule["item"])
    if cond == COND_DEFAULT:
        return rule["default"]
    return rule["conds"][int(cond) - 1]["template"]


def _render_rows(row, index):
    """照 conds 裡的每個編號各選一個樣板，組出一到多筆輸出。

    AI 在這一步只貢獻了編號和值，句子的每一個字都來自 EXTRACTS。
    conds 有幾個編號就回幾筆，item 與 value 相同、text 不同。
    """
    rule = RULE_BY_ITEM[row["item"]]
    allowed = allowed_conds(rule)

    # 去重並保序：AI 回了重複的編號不該變成重複的句子。
    conds = []
    for raw in row["conds"]:
        cond = str(raw).strip()
        if cond not in allowed:
            raise ValueError(
                "extracts 第 %d 筆（%s）的 conds 裡的「%s」不是這條規則的合法編號，"
                "只能是：%s" % (index + 1, row["item"], cond, "、".join(allowed)))
        if cond not in conds:
            conds.append(cond)

    special = [cond for cond in conds if cond in (COND_DEFAULT, COND_MISSING)]
    if special and len(conds) > 1:
        raise ValueError(
            "extracts 第 %d 筆（%s）的 conds 把「%s」和其他編號放在一起：%s；"
            "「%s」與「%s」只能單獨出現"
            % (index + 1, row["item"], special[0], "、".join(conds),
               COND_DEFAULT, COND_MISSING))

    # 編號由小到大，"0" / "X" 這時一定是單獨一個，不會進到排序裡比較。
    conds.sort(key=lambda cond: int(cond) if cond.isdigit() else 0)

    parts = _value_parts(row["value"])
    # 輸出的 value 永遠是字串：多段的接起來，單段的就是它本身。
    value = MULTI_VALUE_JOIN.join(parts) if len(parts) > 1 else parts[0]

    return [{
        "item": row["item"],
        "value": value,
        "text": _render_text(_template_for(rule, cond), parts),
    } for cond in conds]


# ---------------------------------------------------------------------------
# 串成一個 parse
# ---------------------------------------------------------------------------

def _fill(template, name, **values):
    """把值塞進樣板。樣板是人手改的，所以錯誤訊息要講清楚是哪一個、可以用什麼。

    make_report.py 和 make_note.py 各有一份**一模一樣**的這支 —— 兩邊都在套
    設定區的樣板，規則必須一致。合併成一個檔案之後刪掉其中一份即可；在那之前
    改了一邊就要改另一邊（這正是當初兩份慢慢飄掉、訊息長得不一樣的原因）。
    """
    try:
        return template.format(**values)
    except KeyError as exc:
        raise ValueError(
            "樣板 %s 裡有不認得的佔位字串 {%s}，可以用的只有：%s"
            % (name, exc.args[0],
               "、".join("{%s}" % key for key in sorted(values))))
    except (IndexError, ValueError) as exc:
        # ValueError 也接：格式規格打錯（{x:z}）走這一條，而不接的話使用者看到
        # 的是一個沒提到樣板名字的原始例外。
        raise ValueError(
            "樣板 %s 的大括號有問題（%s）；要印出大括號本身請寫成 {{ 與 }}"
            % (name, exc))


def render_notes():
    """把 NOTES 排成 summary 裡的「測項說明」區塊。沒有說明就回空字串。

    回空字串而不是「（無）」：這一段是 Confluence 上寫給人看的補充，沒寫很正常，
    印一個空標題反而像漏了東西。
    """
    if not NOTES:
        return ""

    lines = []
    for one in NOTES:
        if len(NOTES) > 1 and one.get("path"):
            lines.append(_fill(SUMMARY_NOTE_SOURCE, "SUMMARY_NOTE_SOURCE",
                               path=one["path"]))
        # 一份說明可能好幾段，每一段都要縮排，不然第二段會貼到行首看起來像標題。
        for piece in one["text"].split("\n"):
            piece = piece.strip()
            if piece:
                lines.append(SUMMARY_NOTE_INDENT + piece)

    return _fill(SUMMARY_NOTE_BLOCK, "SUMMARY_NOTE_BLOCK",
                 notes="\n".join(lines))


def render_section():
    """summary 裡「判定段落」那一行。"""
    if not SECTION:
        return SUMMARY_SECTION_NONE

    first, last = SECTION_RANGE
    return _fill(SUMMARY_SECTION, "SUMMARY_SECTION",
                 name=SECTION, first=first, last=last, why=SECTION_WHY)


def render_test_result():
    """summary 裡「測試結果」那一行 —— log 自己講的整次判定。"""
    result = TEST_RESULT or {}
    if not result.get("present"):
        return SUMMARY_TEST_RESULT_NONE

    verdict = (result.get("verdict_text") or result.get("verdict")
               or SUMMARY_TEST_RESULT_NO_VERDICT)

    # 算不出時長就換一句樣板，不要印一個空的括號 —— 空括號看起來像資料漏了，
    # 而實際上是 log 裡那一行的時間格式變了（原文仍在 03_report.json 裡）。
    if not result.get("duration"):
        return _fill(SUMMARY_TEST_RESULT_NO_TIME, "SUMMARY_TEST_RESULT_NO_TIME",
                     verdict=verdict)

    return _fill(SUMMARY_TEST_RESULT, "SUMMARY_TEST_RESULT",
                 verdict=verdict,
                 duration=result.get("duration", ""),
                 start_time=result.get("start_time", ""),
                 end_time=result.get("end_time", ""))


def no_cases_verdict():
    """案例清單是空的時候，報告上那一筆判定。

    形狀和 AI 回來、parse 過、_fill_case() 填完的那一筆一樣，所以
    render_summary() 與 build_report_json() 都不必知道這條路存在。

    額外資訊還有的時候也走這裡：那一次 AI 只回 extracts（prompt 要它 verdict
    給 []），判定這一筆由程式接上去。
    """
    return [{
        "case_id": NO_CASES_CASE_ID,
        "case_name": NO_CASES_CASE["case_name"],
        "root_cause": NO_CASES_CASE["root_cause"],
        "action": NO_CASES_CASE["action"],
        # 判定依據留空：沒有案例可以對，就沒有「依據哪一行」這回事。
        # 編一行 log 進去的話，看報告的人會以為真的判過了。
        "evidence": "",
    }]


def ai_failed_verdict():
    """AI 那一通打不通時，報告上那一筆判定。

    形狀和 no_cases_verdict() 一樣（也就是和 AI 回來、parse 過、_fill_case()
    填完的那一筆一樣），所以 render_summary() 與 build_report_json() 都不必知
    道這條路存在。
    """
    return [{
        "case_id": AI_FAILED_CASE_ID,
        "case_name": AI_FAILED_CASE["case_name"],
        "root_cause": AI_FAILED_CASE["root_cause"],
        "action": AI_FAILED_CASE["action"],
        # 判定依據留空：根本沒判過，編一行 log 進去會讓人以為判過了。
        "evidence": "",
    }]


def ai_failed_data():
    """AI 那一通打不通時，拿來組報告的那一份 data。

    extracts 給空的 —— 那些規則**根本沒被問**。額外資訊那一區因此印
    「（沒有抓到額外資訊）」（EXTRACT_RULES 不是空的，所以不會整區消失）。
    那句話和「有問、這次沒命中」長得一樣，分得開的地方是判定那一筆寫著
    AI 分析失敗 —— 兩行是一起讀的。
    """
    return {"extracts": [], "verdict": ai_failed_verdict()}


def no_cases_data():
    """兩份清單都空的時候，拿來組報告的那一份 data（完全沒有呼叫 AI）。

    extracts 給空的：那條路上一條額外資訊規則都沒有，而 render_summary() 看
    EXTRACT_RULES 是空的就整區不出現 —— 和正常判 pre／post 時一樣。
    """
    return {"extracts": [], "verdict": no_cases_verdict()}


def render_summary(data, log_name=""):
    """把 parse 後的 data 組成給人看的 summary 字串。

    這個函式只負責把資料塞進樣板，所有文字都在上面的 SUMMARY_* 常數裡。
    """
    lines = [
        _fill(SUMMARY_EXTRACT_LINE, "SUMMARY_EXTRACT_LINE",
              index=index + 1,
              item=row["item"],
              value=row["value"] or SUMMARY_EMPTY_VALUE,
              text=row["text"].replace("\n", "\n" + SUMMARY_EXTRACT_INDENT))
        for index, row in enumerate(data["extracts"])
    ]

    blocks = [
        _fill(SUMMARY_VERDICT_BLOCK, "SUMMARY_VERDICT_BLOCK",
              index=index + 1, **row)
        for index, row in enumerate(data["verdict"])
    ]

    extracts = "\n".join(lines) if lines else SUMMARY_EMPTY

    # 額外資訊那一區：規則集裡一條都沒有（階段頁）就整區不出現。「這次沒命中」
    # 和「這個階段根本沒有額外資訊規則」不一樣，而 0 筆看起來是前者。
    extract_block = SUMMARY_EXTRACT_BLOCK_NONE
    if EXTRACT_RULES:
        extract_block = _fill(SUMMARY_EXTRACT_BLOCK, "SUMMARY_EXTRACT_BLOCK",
                              extract_count=len(data["extracts"]),
                              extracts=extracts)

    return _fill(
        SUMMARY_TEMPLATE, "SUMMARY_TEMPLATE",
        title=SUMMARY_TITLE,
        log_name=log_name,
        rules_source=RULES_SOURCE,
        test_result=render_test_result(),
        section=render_section(),
        notes=render_notes(),
        extract_block=extract_block,
        extract_count=len(data["extracts"]),
        verdict_count=len(data["verdict"]),
        extracts=extracts,
        verdict=SUMMARY_VERDICT_SEPARATOR.join(blocks) if blocks else SUMMARY_EMPTY,
    )


def make_parser(log_text, first=0, last=0):
    """回一支 parse 給 ask() 用。包成閉包是因為檢查需要 log 原文。

    所有檢查都必須在這個 parse 裡面，失敗才吃得到 ask() 的重問；
    搬到 ask() 回來之後做，重問永遠觸發不到（見 ai_utils.as_json 的註解）。

    first／last 是「判定只能用這幾行」的範圍，相對於 log_text 本身。送進
    prompt 的就只有那一段時給 0 —— 送什麼就是範圍，不必再驗一次。
    """
    raw_lines = log_text.splitlines()

    def parse(text):
        # 原始回覆進 DEBUG —— 重問時這一支會被叫第二次，所以**被擋下來的那一
        # 份也留得住**。「AI 回了什麼」和「程式為什麼不收」要能對照，不然格式
        # 類的問題只能用猜的。
        logger.debug("AI 原始回覆（%d 字元）：\n%s", len(text or ""), text)

        data = ai_utils.as_json(text, require=("extracts", "verdict"))

        # 一、形狀
        _check_objects(data["extracts"], AI_EXTRACT_KEYS, "extracts")
        _check_objects(data["verdict"], AI_VERDICT_KEYS, "verdict")

        # 二、verdict 的筆數
        _check_verdict_count(data)

        # 三、案例編號的查表驗證
        _check_names_are_defined(data)

        # 四、值的來源驗證
        _check_values_come_from_log(data, log_text)

        # 五、evidence 落在這次判定的那一段裡
        if CHECK_EVIDENCE_IN_SECTION and first:
            _check_evidence_in_section(data, raw_lines, first, last)

        # 六、用樣板組句子（編號不合法會在這裡擋下）
        #     一筆的 conds 有幾個編號就展開成幾筆。
        rendered = []
        for index, row in enumerate(data["extracts"]):
            rendered.extend(_render_rows(row, index))
        data["extracts"] = rendered

        # 七、案例欄位查表填入
        data["verdict"] = [_fill_case(row) for row in data["verdict"]]
        return data

    return parse


# ---------------------------------------------------------------------------
# 把報告寫成 JSON 檔
# ---------------------------------------------------------------------------

def report_output_path(from_argv):
    """決定報告 JSON 寫到哪裡。回空字串表示不寫。

    命令列的 -o 優先，而且照一般習慣相對於執行時的工作目錄（argparse 拿到的就是
    原樣，不動它）。沒給 -o 才看設定區的 REPORT_OUT，而那個的相對路徑是相對於
    本腳本所在的資料夾 —— 和 RULES_JSON 同一個規則。
    """
    if from_argv:
        return from_argv

    configured = (REPORT_OUT or "").strip()
    if not configured:
        return ""

    if os.path.isabs(configured):
        return configured
    return os.path.join(_HERE, configured)


def build_report_json(data, report, log_path):
    """把一次分析的結果組成要寫進檔案的物件。

    鍵用的是 EXTRACT_KEYS／VERDICT_KEYS，不是把 data 的列整個倒出來 —— AI 回的
    列上還有 conds 這種只在過程中用到的鍵，那是「AI 選了哪幾個編號」，不是報告
    的內容，流出去只會讓接手的人以為那也是契約的一部分。
    """
    return {
        "title": SUMMARY_TITLE,
        "log": log_path,
        # 兩步跑的時候，log 的內容是從這一份 JSON 來的，不是從上面那個路徑讀
        # 的。直接讀檔時是空字串。
        "log_json": LOG_JSON_SOURCE,
        "rules_source": RULES_SOURCE,
        # 這一次**有幾條額外資訊規則**，不是抓到幾筆。接手的程式要分得出
        # 「這次沒命中」（有規則、extracts 是空的）和「根本沒有額外資訊規則」
        # —— make_note.py 的「額外資訊」那一區就靠它決定要不要整區
        # 不印。沒有這個鍵的舊報告照原本的行為走。
        "extract_rules": len(EXTRACT_RULES),
        # 判定的是哪一段。接手的程式要能分出「這份報告在講 pre」和「在講
        # main」，而從案例編號上看不出來 —— 編號是 Confluence 上寫的，哪一頁
        # 都可以叫 CASE-001。
        "section": {"name": SECTION,
                    "lines": list(SECTION_RANGE),
                    "why": SECTION_WHY},
        # log 自己講的整次判定（post 之後那個結果區塊）。和 section 分開放：一個是
        # log 直接講的事實，一個是這支腳本挑的段落，接手的程式要分得出來。
        "test_result": {
            "present":    bool(TEST_RESULT.get("present")),
            "verdict":    TEST_RESULT.get("verdict", ""),
            "passed":     (TEST_RESULT.get("verdict", "") in PASS_VERDICTS
                           if TEST_RESULT.get("present") else None),
            "duration":   TEST_RESULT.get("duration", ""),
            "start_time": TEST_RESULT.get("start_time", ""),
            "end_time":   TEST_RESULT.get("end_time", ""),
            "lines":      TEST_RESULT.get("lines"),
        },
        "notes": [{"text": one.get("text", ""), "source": one.get("path", "")}
                  for one in NOTES],
        "extracts": [{key: row.get(key, "") for key in EXTRACT_KEYS}
                     for row in data["extracts"]],
        "verdict": [{key: row.get(key, "") for key in VERDICT_KEYS}
                    for row in data["verdict"]],
        "report": report,
    }


def write_report_json(path, payload):
    """寫檔。成功回 True，寫不進去回 False（報告已經印在 stdout 上了）。

    寫不進去**不讓整支失敗**：報告本身已經印出來了，分析也真的做完了，為了一個
    寫檔權限把結果丟掉不划算。但要大聲講，不然會以為檔案寫好了。
    """
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except (IOError, OSError) as exc:
            logger.warn("建不出資料夾 %s（%s），報告沒寫成檔案"
                        % (folder, getattr(exc, "strerror", exc)))
            return False

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except (IOError, OSError) as exc:
        logger.warn("寫不進 %s（%s），報告沒寫成檔案"
                    % (path, getattr(exc, "strerror", exc)))
        return False

    logger.info("報告     : %s（%d 字元）" % (path, len(text)))
    return True


def main_report():
    global SECTION, SECTION_WHY, SECTION_RANGE, TEST_RESULT, LOG_JSON_SOURCE

    # Windows 的主控台預設不是 UTF-8，中文會變亂碼或直接丟 UnicodeEncodeError。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(
        description="把切好段的 log JSON 和 Confluence 收下來的規則 JSON "
                    "合起來分析",
        epilog='例：show_log.py mylog.log --json --text > 01_log.json'
               ' && %(prog)s --log-json 01_log.json -o 03_report.json')
    parser.add_argument("--log-json", metavar="JSON",
                        help="【預設的跑法】吃 show_log.py --json --text 產的"
                             "那一份：裡面已經切好段、帶著每一段的原文，"
                             "所以這一步不再讀 log 檔")
    parser.add_argument("log", nargs="?", metavar="log 路徑",
                        help="一步跑完用的：直接給 log，這支自己切段"
                             "（結果和 --log-json 相同）。"
                             "和 --log-json 不能一起給；兩個都不給就用設定區的"
                             " LOG_FILENAME")
    parser.add_argument("--paths", action="append", metavar="路徑",
                        help="頁面階層的路徑，逗號分隔，例如 "
                             '"v1.0, ssd, feat, p1"。給了就先去 Confluence 收一次'
                             "規則並覆寫 RULES_JSON；可以重複給好幾條")
    parser.add_argument("--rules", metavar="JSON",
                        help="臨時改讀別的規則 JSON，不動設定區的 RULES_JSON")
    parser.add_argument("-o", "--out", metavar="JSON",
                        help="把報告也寫成這個 JSON 檔（相對於執行時的工作目錄）；"
                             "不給就看設定區的 REPORT_OUT，那個也空的就只印在畫面上")
    parser.add_argument("--phase", metavar="段落", choices=SECTION_NAMES,
                        help="指定判定哪一段（%s）；不給就自動挑第一個失敗的"
                             "那一段（照 JSON 裡各段自己的判定，不掃 log）"
                             % "／".join(SECTION_NAMES))
    parser.add_argument("--dry-run", action="store_true",
                        help="把 prompt 印出來就結束，不呼叫 AI"
                             "（看切段對不對、送進去的是哪幾行）")
    parser.add_argument("--facts", action="store_true",
                        help="只把從 log 讀到的內容印成 JSON 就結束："
                             "整次的判定（PASS／FAIL）、執行時間、"
                             "device／pattern 欄位、五段的行號與原文。"
                             "不需要規則、不呼叫 AI")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    if args.log_json and args.log:
        raise SystemExit(
            "--log-json 和 log 路徑不能一起給：一份已經切好段了，一份要現場切，"
            "兩份不保證是同一個檔案的內容。\n"
            "（要分析 %s 就不要給 --log-json；要用那份 JSON 就不要給 log 路徑）"
            % args.log)
    if args.rules and args.paths:
        raise SystemExit("--rules 和 --paths 不能一起給：一個是「讀現成的這份」，"
                         "一個是「現在去收一份」。")

    # log 參數本來是規則 JSON 的位置（舊版的第一個參數），所以指到 .json 時特別
    # 提一句 —— 不然它會被當成 log 讀進去，然後得到一個「AI 什麼都沒抓到」的
    # 結果，而那個結果看起來像規則寫壞了，離成因很遠。
    if args.log and args.log.lower().endswith(".json"):
        logger.warn("第一個參數現在是 **log 的路徑**，不是規則 JSON。")
        logger.warn("要指定規則檔請用 --rules %s。" % args.log)

    # 規則：--paths 就現在去收，否則讀現成的那一份。
    #
    # 「收」和「載」分成兩步，中間夾著切段 —— 載的時候要知道判定哪一段（段落
    # 不同、案例清單就不同），而那要先把 log 切開才知道。
    if args.paths:
        code, out = collect_rules(args.paths)
        if code == 2:
            logger.error("規則沒收到（收集腳本回 2），不分析 —— 少收一頁的規則拿去跑"
                         "分析只會得到安靜的錯答案。")
            return 1
        if code == 1:
            logger.warn("收集腳本回報格式問題（見上面），JSON 照產，繼續分析。")
        rules_path = out
    else:
        rules_path = args.rules or RULES_JSON

    # log 從哪來：一份現成的 JSON（已經切好段），或一個 log 檔（現場切）。
    #
    # 兩條路在這裡就匯合成同樣的三樣東西 —— doc、log_text、log_path ——
    # 底下每一步都只看這三個，所以不會有「JSON 那條路少走了某個檢查」。
    if args.log_json:
        LOG_JSON_SOURCE = os.path.abspath(args.log_json)
        doc, log_text, log_path = load_log_doc(LOG_JSON_SOURCE)
    else:
        # log 的路徑照一般命令列習慣，相對於執行時的工作目錄；設定區的
        # LOG_FILENAME 則相對於 tools/，和 RULES_JSON 一致。
        if args.log:
            log_path = os.path.abspath(args.log)
        else:
            log_path = os.path.join(_HERE, LOG_FILENAME)

        if not os.path.isfile(log_path):
            logger.error("找不到 log：%s" % log_path)
            if os.path.isdir(log_path):
                logger.error("（那是一個目錄，不是檔案）")
            return 1

        # utf-8-sig：log 由 Windows 上的工具產生，而那邊的編輯器會在檔頭寫一個
        # BOM。用 utf-8 讀的話那三個位元組會變成第一行開頭的一個看不見的字元，
        # 症狀是「第一行就是比對不到」，而肉眼看那一行完全正常。沒有 BOM 時行為
        # 與 utf-8 相同。pps_log_utils 讀檔用的也是這一個，兩邊一致。
        with open(log_path, "r", encoding="utf-8-sig",
                  errors="replace") as handle:
            log_text = handle.read()

        doc = split_log(log_text, path=log_path)

    if not log_text.strip():
        logger.error("log 是空的：%s" % (LOG_JSON_SOURCE or log_path))
        return 1

    # 挑段落 → 載那一段的案例清單。
    TEST_RESULT = doc.get("test_result") or {}

    # --facts 在挑段落**之前**就結束：切不出階段的 log 會讓 pick_section()
    # 直接失敗，而那種 log 正是最需要看一眼內容的。
    if args.facts:
        print(json.dumps(collect_facts(doc, log_path),
                         ensure_ascii=False, indent=2))
        logger.info("--facts：log 的內容印在 stdout，沒有讀規則也沒有呼叫 AI。")
        return 0

    section, why = pick_section(doc, args.phase or "")
    phase = PHASE_BY_SECTION[section]

    sent_text, first, last = section_lines(doc, section)
    SECTION, SECTION_WHY, SECTION_RANGE = section, why, (first, last)

    if not first:
        # present 但一行都沒有：結束標記就落在它的第一行，而那一行屬於下一段。
        logger.error("%s 段一行都沒有，沒有東西可以判定 —— 它的結束標記就落在第一行。"
                     % section)
        logger.error("（--phase 可以指定別的段）")
        return 1

    load_rules(rules_path, phase)

    # 送進 prompt 的是哪些行：
    #
    #   pre／post 只送那一段。那兩頁上沒有額外資訊規則，所以沒有「規則指到別
    #             一段」的問題，而送整份只是讓 prompt 大好幾倍。
    #   main      看設定區的 MAIN_SECTIONS，預設也只送那一段。
    #
    # _check_evidence_in_section()（evidence 落在第幾行）只有在**整份** log 都
    # 送進去時才開：行號是拿 AI 回的那一行去 prompt 裡的文字數出來的，送的不是
    # 整份的話數出來的是「第幾行**在送出去的那幾段裡**」，和段落的絕對行號不是
    # 同一個座標系 —— 開著會把每一筆都擋掉。而送的只有那一段時，那一關本來就
    # 沒有東西可以擋：prompt 裡每一行都在範圍內。
    whole = set(MAIN_SECTIONS) == set(pps_log_utils.SECTION_ORDER)
    if phase:
        check_first, check_last = 0, 0
        sent_what = "%s 段的第 %d - %d 行" % (section, first, last)
    elif whole:
        sent_text = log_text
        check_first, check_last = first, last
        sent_what = "整份 log，判定限第 %d - %d 行" % (first, last)
    else:
        unknown = [one for one in MAIN_SECTIONS
                   if one not in pps_log_utils.SECTION_ORDER]
        if unknown:
            logger.error("設定區的 MAIN_SECTIONS 有不認得的段落名稱：%s"
                         % "、".join(unknown))
            logger.error("可以用的是：%s"
                         % "、".join(pps_log_utils.SECTION_ORDER))
            return 2
        sent_text = sections_text(doc, MAIN_SECTIONS)
        check_first, check_last = 0, 0
        if not sent_text.strip():
            logger.error("MAIN_SECTIONS 那幾段（%s）在這份 log 裡一行都沒有，"
                         "prompt 裡會沒有 log。" % "、".join(MAIN_SECTIONS))
            return 1
        sent_what = ("%s 段的第 %d - %d 行" % (section, first, last)
                     if tuple(MAIN_SECTIONS) == (section,)
                     else "%s 這幾段（%s 是第 %d - %d 行）"
                          % ("、".join(MAIN_SECTIONS), section, first, last))

    prompt = build_prompt(sent_text, name=section, first=first, last=last,
                          whole=whole)
    provider, url, share_code = ai_utils.split_connection(AI_CONNECTION)
    # shareCode 全值進 DEBUG（所以只落在 run.log，不送那個系統的畫面）。
    # ai_utils 那邊只記長度 —— 對「冒號切在哪裡」夠用，但對「是不是換了一組」
    # 不夠。這是使用者明確要的。
    logger.debug("shareCode : %s", share_code)

    # 這幾行走 stderr，stdout 就只有 JSON。
    logger.info("log      : %s（%d 字元）" % (log_path, len(log_text)))
    if LOG_JSON_SOURCE:
        logger.info("log JSON : %s（已經切好段，沒有再讀 log 檔）" % LOG_JSON_SOURCE)
    print_sections(doc, section, why)
    print_test_result(doc)
    warn_verdict_mismatch(doc)
    # 這一次到底會不會問 AI。兩份清單都空的時候才完全不問 —— 只缺案例清單的
    # 話，額外資訊那一半照問（那正是使用者要的東西）。
    ask_ai = bool(EXTRACT_RULES or CASE_TABLE)

    # 端點／shareCode／prompt 這三行只有真的要問 AI 時才印。不問的時候印了會
    # 誤導 —— 看起來像「送出去了」，而其實那條路一個 byte 都不會送。
    if ask_ai:
        logger.info("端點     : %s" % url)
        logger.info("shareCode: %d 字元" % len(share_code))
        logger.info("prompt   : %d 字元（送進去的是 %s）"
                    % (len(prompt), sent_what))
        # 全文走 DEBUG：-v 才印。真的送出去的就是這一份（下面交給
        # ai_utils.ask() 的是同一個變數），重問那一次送的是這一份再加上
        # ai_utils.REASK_HINT。要單獨拿這一份就用 --dry-run（走 stdout）。
        logger.debug("prompt 全文：\n%s", prompt)
    logger.info("規則來源 : %s" % RULES_SOURCE)
    for rule in EXTRACT_RULES:
        logger.info("規則     : %-6s %-7s 條件 %d 條，可回 %s"
                    % (rule["ident"], rule["item"], len(rule["conds"]),
                       "/".join(allowed_conds(rule))))
    where_cases = ("，來自 phase_cases.%s" % phase) if phase else "，來自 cases"
    if CASE_TABLE:
        logger.info("案例     : %d 個（%s）%s%s"
                    % (len(CASE_TABLE), "、".join(sorted(CASE_TABLE)), where_cases,
                       "，只回一筆（清單順序＝優先順序）" if SINGLE_VERDICT
                       else "，符合幾個回幾筆"))
    else:
        # 0 個時不印空括號。「（）」看起來像清單讀壞了，而真正的情況是
        # 那一頁還沒寫 —— 底下那兩句 ⚠️ 會把成因講完。
        logger.info("案例     : 一個都沒有%s" % where_cases)

    if NO_EXTRACTS_WHY:
        # 額外資訊清單是空的。**不失敗** —— 報告上那一區整區不出現（空字串），
        # 其餘照出。判 pre／post 時不會走到這裡（那一份本來就是空的，見
        # NO_EXTRACTS_WHY 的註解）。
        logger.warn("%s", NO_EXTRACTS_WHY)
        logger.warn("沒有額外資訊可以抓，所以報告上 [額外資訊] 那一區不出現"
                    "（不是「0 筆」—— 那看起來像這次沒命中）。")

    if NO_CASES_WHY:
        # 案例清單是空的。**不失敗** —— 報告照出，那一筆判定寫明找不到清單，
        # 其餘（額外資訊、判定段落、整次的判定、執行時間、device／pattern 欄位）
        # 都還是真的。
        #
        # 判定那一半不問 AI：prompt 裡那句話是「只能從案例清單裡選」，清單空的
        # 就沒有東西可選，問了只會逼它回 UNKNOWN 或自己編一個。
        logger.warn("%s", NO_CASES_WHY)
        if ask_ai:
            logger.warn("沒有案例可以對，所以這一次只問額外資訊 —— 報告上那一筆"
                        "判定寫「%s」。" % NO_CASES_CASE["case_name"])
        else:
            logger.warn("沒有案例可以對，所以不呼叫 AI —— 報告上那一筆判定寫"
                        "「%s」，其餘內容照出。" % NO_CASES_CASE["case_name"])

    if not ask_ai:
        data = no_cases_data()

        if args.dry_run:
            # 沒有 prompt 可印（兩份清單都空的，印出來只會誤導），所以這條路上
            # --dry-run 直接把報告印在 stdout。
            logger.info("--dry-run：兩份清單都是空的，本來就不會呼叫 AI。")

    else:
        if args.dry_run:
            # prompt 走 stdout，上面那些診斷走 stderr，所以 > 出來的就只有 prompt。
            print(prompt)
            logger.info("--dry-run：prompt 印在 stdout，沒有呼叫 AI。")
            return 0

        ai_failed = False
        try:
            data = ai_utils.ask(
                url, prompt,
                share_code=share_code,
                api_key=AI_API_KEY,
                timeout=AI_TIMEOUT_SECONDS,
                retries=AI_RETRIES,
                verify_ssl=AI_VERIFY_SSL,
                parse=make_parser(sent_text, check_first, check_last),
                reask=AI_REASK,
            )
        except ai_utils.AiError as exc:
            logger.error("AI 呼叫失敗（%s）：%s" % (getattr(exc, "code", "AI"), exc))
            if not AI_FAIL_REPORT:
                return 1
            # 報告照出，判定那一筆寫 AI 分析失敗。log 自己講的那些事實（判定段
            # 落、整次的判定、執行時間、device／pattern 那十幾格）不經過 AI，
            # 全部還在。
            logger.warn("照樣產出報告 —— 判定那一筆寫「%s」，額外資訊這次沒有問"
                        "到。（設定區的 AI_FAIL_REPORT）"
                        % AI_FAILED_CASE["case_name"])
            data = ai_failed_data()
            ai_failed = True

        if NO_CASES_WHY and not ai_failed:
            # 這一次送的是只做「第一件事」的那份 prompt，AI 回的 verdict 是空
            # 陣列（_check_verdict_count() 擋著，不是空的就重問），判定這一筆
            # 由程式接上去。
            data["verdict"] = no_cases_verdict()

    # 要看原始 JSON 就把這行的註解拿掉。
    # print(json.dumps(data, ensure_ascii=False, indent=2))

    try:
        report = render_summary(data, log_name=os.path.basename(log_path))
    except ValueError as exc:
        logger.error("summary 樣板有問題：%s" % exc)
        return 1

    # 先印再寫。報告是主產出，不能因為寫檔那一步出事就看不到。
    print(report)

    out_path = report_output_path(args.out)
    if out_path:
        write_report_json(out_path, build_report_json(data, report, log_path))

    return 0


if __name__ == "__main__":
    sys.exit(main_report())
