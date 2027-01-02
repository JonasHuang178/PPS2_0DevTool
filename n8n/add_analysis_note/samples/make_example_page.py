#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""產生 samples/example_page.md —— 那份範例集**不是手寫的**。

每一個範例的「額外資訊表格」在這裡是一份資料（EXAMPLES），這一支把它組成
Confluence 的 storage HTML，然後走真的那條路：

    表格 → parse_rules()（problems 必須是空的）
         → rules_text_from_json() → _render_rows()（AI 的回覆手填）
         → build_text() → 04_note.txt

所以範例集裡的 04_note.txt 和真的跑一次長得一樣；規則的格式錯了（編號跳號、少了
預設輸出、合併儲存格…）這一支會直接失敗，不會產出一份看起來對的文件。

改範例就改 EXAMPLES / OVERRIDE，然後：

    python n8n/add_analysis_note/samples/make_example_page.py

唯一手填的是 AI 那一步（哪幾條條件成立、取到什麼值），因為那一步要連線。
這一支不參與任何流程，只是文件的產生器。
"""

import io, json, os, sys

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

# 三步以前是三支模組，現在是同一個檔案裡的三段。名字沒有撞，所以三個別名指到
# 同一個模組就好 —— 下面哪個函式屬於哪一步，看別名就知道。
import add_analysis_note as _tool

collect = analyze = fmt = _tool

EXTRACT_HEAD = [u"編號", u"項目名稱", u"怎麼找", u"要取什麼", u"多筆處理",
                u"輸出條件", u"輸出"]
# 「適用案例」是可有可無的欄，所以只有真的有範例填它的時候才加進表頭 ——
# 每一個範例都多一個空欄的話，十幾張表會一起變寬，而那一欄和它們無關。
ONLY_CASES_HEAD = u"適用案例"


def _extract_head(rows):
    if any(len(row) > len(EXTRACT_HEAD) for row in rows):
        return EXTRACT_HEAD + [ONLY_CASES_HEAD]
    return EXTRACT_HEAD
CASE_HEAD = [u"編號", u"案例名稱", u"判定條件", u"根本原因", u"處理方式",
             u"JIRA 連結"]


def _cell(value):
    if isinstance(value, list):
        if not value:
            return u"<td><p></p></td>"
        return u"<td>%s</td>" % u"".join(u"<p>%s</p>" % one for one in value)
    return u"<td><p>%s</p></td>" % value


def _table(head, rows):
    out = [u"<table><tbody><tr>%s</tr>"
           % u"".join(u"<th><p>%s</p></th>" % one for one in head)]
    for row in rows:
        out.append(u"<tr>%s</tr>" % u"".join(_cell(one) for one in row))
    out.append(u"</tbody></table>")
    return u"".join(out)


def storage(note, extract_rows, case_rows):
    parts = []
    if note:
        parts += [u"<p>測項說明</p>"] + [u"<p>%s</p>" % one for one in note]
    parts += [u"<p>額外資訊</p>", _table(_extract_head(extract_rows), extract_rows)]
    parts += [u"<p>案例清單</p>", _table(CASE_HEAD, case_rows)]
    return u"".join(parts)


def load(note, extract_rows, case_rows):
    """表格 → 載進 make_report 的規則。回 problems（應該是空的）。"""
    got = collect.parse_rules(storage(note, extract_rows, case_rows))
    data = {"extracts": got["extracts"], "cases": got["cases"],
            "notes": [{"text": got["note"], "path": ""}] if got["note"] else [],
            "phase_cases": {"pre": [], "post": []}}
    extracts, cases, notes, only_cases = analyze.rules_text_from_json(
        data, "<範例>")
    analyze.EXTRACTS, analyze.CASES, analyze.NOTES = extracts, cases, notes
    analyze.ONLY_CASES_BY_ITEM = only_cases
    analyze.EXTRACT_RULES = analyze._parse_extract_rules()
    analyze.RULE_BY_ITEM = dict((r["item"], r) for r in analyze.EXTRACT_RULES)
    analyze.CASE_TABLE = analyze._parse_case_table()
    return got["problems"], extracts, notes


def note_text(ai_rows, case_id, evidence, notes):
    """手填的 AI 回覆 → 04_note.txt。"""
    out = []
    for index, row in enumerate(ai_rows):
        out.extend(analyze._render_rows(row, index))
    verdict = [analyze._fill_case({"case_id": case_id, "evidence": evidence})]

    # 「適用案例」的過濾走真的那一支，不在這裡自己寫一份 —— 範例集的價值就在於
    # 它和實際跑出來的一字不差。它順便填 GATED_AWAY，下面那個數字要用。
    data = {"extracts": out, "verdict": verdict}
    analyze.filter_extracts_by_case(data, analyze.ONLY_CASES_BY_ITEM)
    out = data["extracts"]

    report = {"log": "E21T_run.log", "section": {"name": "main"},
              "extract_rules": max(0, len(analyze.EXTRACT_RULES)
                                   - analyze.GATED_AWAY),
              "extracts": out, "verdict": verdict,
              "notes": [{"text": one["text"], "source": one["path"]}
                        for one in notes]}
    return fmt.build_text(report)


# -------------------------------------------------------------------------
# 範例資料
# -------------------------------------------------------------------------

NOTE = [u"本測項測 device 是否正常運作：寫入 pattern 0x55AA 之後讀回比對。"]

CASES = [[u"CASE-003", u"讀回資料不符",
          u'有 [ ERR ] 的行含 "Mismatch at LBA"。',
          u"E21T 這一支的 read retry 次數比通則少，邊界 block 容易讀錯。",
          u"先確認是不是量測誤差，再回報給 p1 的負責人。", u"PPS-1330"]]

ERR_LINE = (u"[2026/11/19 19:38:52:918004(0000:00:01:294810)] [ ERR    ] "
            u"Mismatch at LBA 0x000A3F00, expected 0x55 got 0x5D")
ERR_VALUE = u"Mismatch at LBA 0x000A3F00, expected 0x55 got 0x5D"
DUMP = u"  R0 : 0x00000000   R1 : 0xDEADBEEF\n  R2 : 0x00000010   R3 : 0x00000000"

HIT = ("CASE-003", ERR_LINE)
MISS = ("UNKNOWN", "")

EXAMPLES = [

dict(id=u"例 1", title=u"取一行裡的一個值，取不到要有自己的句子",
 log=[u"[2026/11/19 19:37:19:118003(0000:00:00:001186)] [ MSG    ] Test Mode: Debug"],
 rows=[[u"K-001", u"測試模式",
        u'找含 "Test Mode:" 的那一行',
        u'取 "Test Mode:" 冒號後面到行尾的字，前後空白去掉。不要帶行首的時間戳與 [ MSG ]，也不要把 "Test Mode:" 本身帶進來',
        u"只取第一個",
        [u"1. 這一條一次都沒命中。"],
        [u"0. <取到的內容>", u"1. 找不到 Test Mode"]]],
 outcomes=[(u"log 裡有那一行",
            [{"item": u"測試模式", "value": u"Debug", "conds": ["0"]}], HIT),
           (u"整份 log 都沒有那一行",
            [{"item": u"測試模式", "value": u"", "conds": ["1"]}], HIT)],
 why=[u"`怎麼找` 負責定位（哪一行）、`要取什麼` 負責界線（那一行裡的哪一段）。"
      u"兩件事分開寫，是因為取到的值會被程式拿去跟 log 原文比對 —— 而 `Debug`、"
      u"`Test Mode: Debug`、整行含時間戳**三個都真的在 log 裡**，三個都過得了比"
      u"對。界線沒寫清楚，句子就會變成「測試模式: Test Mode: Debug」。",
      u"`輸出` 的 `0.` 是預設句（所有條件都不成立時那一句），一定要有，而且要手"
      u"打 `0.` —— Confluence 的自動編號清單從 1 開始，表達不出 0。",
      u"`輸出條件` 的 `1.` 寫「一次都沒命中」是為了**自己決定沒找到時的措辭**。"
      u"不寫這一條的話，程式會用內建樣板印 `未找到：測試模式`。"]),

dict(id=u"例 2", title=u"同一行取兩個值",
 log=[u"[2026/11/19 19:37:19:220114(0000:00:00:001200)] [ MSG    ] Find the 'test.csv' from '/tmp/test'"],
 rows=[[u"K-002", u"測試檔案",
        u'找含 "Find the" 且含 "from" 的那一行',
        u'取兩個值，依這個順序：1) 第一個單引號裡的檔名 2) "from" 後面單引號裡的路徑。單引號本身不要帶進來',
        u"只取第一個", [], [u"取得到 <取到的內容1>（在 <取到的內容2>）"]]],
 outcomes=[(None, [{"item": u"測試檔案", "value": [u"test.csv", u"/tmp/test"],
                    "conds": ["0"]}], HIT)],
 why=[u"`要取什麼` 說「取兩個值」時，AI 回的 `value` 是**陣列**，兩段各自拿去跟"
      u" log 比對；句子就用帶序號的 `<取到的內容1>`、`<取到的內容2>` 指定插哪一"
      u"段。不帶序號的 `<取到的內容>` 等於第一段，所以單值規則不受影響。",
      u"`輸出條件` 整格空白 = 沒有情況要分，`輸出` 整格就是那一句（連 `0.` 都不"
      u"必寫）。",
      u"**兩個值都要寫進句子。** 程式是看句子裡用到第幾號佔位字串來決定「要取幾"
      u"段」的 —— 句子只寫 `<取到的內容1>` 的話，prompt 裡的範例會示範成單值，"
      u"第二個值大概就不會被取回來。"]),

dict(id=u"例 3", title=u"命中幾次就印幾行",
 log=[ERR_LINE,
      u"[2026/11/19 19:38:55:110233(0000:00:01:297002)] [ ERR    ] Erase timeout on block 0x1F2"],
 rows=[[u"K-003", u"錯誤訊息",
        u"找 level 欄是 [ ERR ] 的每一行",
        u"取 level 後面到行尾的字，前後空白去掉。不要帶時間戳與 [ ERR ]",
        u"全部列出",
        [u"1. 這一條一次都沒命中。"],
        [u"0. <取到的內容>", u"1. 這次沒有任何 ERR"]]],
 outcomes=[(u"兩個 ERR",
            [{"item": u"錯誤訊息", "value": ERR_VALUE, "conds": ["0"]},
             {"item": u"錯誤訊息", "value": u"Erase timeout on block 0x1F2",
              "conds": ["0"]}], HIT),
           (u"一個 ERR 都沒有",
            [{"item": u"錯誤訊息", "value": u"", "conds": ["1"]}], MISS)],
 why=[u"`多筆處理` 填「全部列出」，命中幾次就輸出幾筆，依在 log 裡出現的順序。"
      u"樣板只寫一次，句子長出好幾句 —— 這是一條規則變成多行的**唯一**來源。",
      u"填「只取第一個」的話，兩個 ERR 只會印第一個。",
      u"`[ WRN ]` 的警告清單照同一個模子寫就有：把 `怎麼找` 換成 level 是"
      u" `[ WRN ]`、句子換成「警告：…」。警告不會讓測試失敗，但常常是下一次失敗"
      u"的前兆，票上有它回頭查比較快。"]),

dict(id=u"例 4", title=u"取最前面那一段（沒有時間戳的區塊）",
 log=[u"[Device Info]", u"DeviceName      : 0x5021", u"Capacity        : 512 GB",
      u"Version         : EDFM10.3"],
 rows=[[u"K-004", u"裝置容量",
        u"在最前面的 [Device Info] 區塊裡找 Capacity 那一行（那一段沒有時間戳）",
        u"取冒號後面到行尾，前後空白去掉",
        u"只取第一個", [], [u"<取到的內容>"]]],
 outcomes=[(None, [{"item": u"裝置容量", "value": u"512 GB", "conds": ["0"]}], HIT)],
 why=[u"額外資訊的規則**指得到 `[Device Info]` 這種前置區塊** —— 判 main 的時候"
      u"送進 prompt 的是**整份** log，就是為了這個。",
      u"代價是這種規則在判 pre／post 時完全不會被問（那兩頁上沒有額外資訊表），"
      u"所以 pre 失敗的 log 跑出來不會有 `*額外資訊*` 那一區。那是設計，不是收"
      u"漏了。",
      u"`要取什麼` 要講「那一段沒有時間戳」，不然 AI 會照別的行的樣子去切。"]),

dict(id=u"例 5", title=u"一筆資料、兩個條件同時成立 → 兩句話",
 log=[u"[2026/11/19 19:39:03:150220(0000:00:01:450070)] [ MSG    ] Binary(E21T) Version : Pattern(E21T) -g0011223344556677-dirty Branch : feature/e21t-retry (Nov 18 2026 - 09:02:41),......"],
 rows=[[u"K-005", u"韌體分支",
        u'找含 "Branch :" 的那一行',
        u'取兩個值：1) "Branch :" 後面到左括號前的分支名 2) "-g" 後面那串雜湊（不含 -dirty）',
        u"只取第一個",
        [u"1. 取到的分支名不是 master 也不是 main。", u'2. 那一行含 "-dirty"。'],
        [u"0. <取到的內容1>（<取到的內容2>）",
         u"1. 注意：韌體不是正式分支 —— <取到的內容1>",
         u"2. 注意：韌體是 dirty build，有未提交的改動"]]],
 outcomes=[(u"feature 分支、而且是 dirty build",
            [{"item": u"韌體分支",
              "value": [u"feature/e21t-retry", u"g0011223344556677"],
              "conds": ["1", "2"]}], HIT),
           (u"master、乾淨的 build",
            [{"item": u"韌體分支", "value": [u"master", u"g0011223344556677"],
              "conds": ["0"]}], MISS)],
 why=[u"AI 把**每一條**條件都判過，成立的編號都放進 `conds`，所以兩條都成立就印"
      u"兩句（值相同、句子不同）。",
      u"**有任何條件成立時，`0.` 那句就不出現** —— 第一份 note 上看不到「韌體分"
      u"支 feature/e21t-retry（g0011…）」。",
      u"兩條條件示範了兩種寫法：第 1 條在講**取到的值**，第 2 條在講**那一行有沒"
      u"有某個字串**。兩種都合法，AI 照字面判。",
      u"條件編號要從 1 連號編到 N，`0.` 只給預設句 —— 跳號會被擋下來。"]),

dict(id=u"例 6", title=u"兩段查找：找到 A 這一行，再去 B 那一行取值",
 log=[u"[2026/11/19 19:37:18:700000(0000:00:00:000540)] [ MSG    ] Find the v1.0 device version",
      u"[2026/11/19 19:37:18:710000(0000:00:00:000550)] [ MSG    ] Device Version : EDFM10.3  SN : FEDCBA9876543210"],
 rows=[[u"K-006", u"裝置版本與序號",
        u'先找含 "Find the v1.0 device version" 的那一行。找到了之後，再往下找第一行含 "Device Version :" 的那一行 —— 要取的值在那一行上。找不到第一行就整條不算命中',
        u'從第二行取兩個值：1) "Device Version :" 後面到兩個空白前的版本號 2) 同一行 "SN :" 後面那串序號',
        u"只取第一個",
        [u"1. 這一條一次都沒命中。"],
        [u"0. <取到的內容1>，序號 <取到的內容2>",
         u"1. log 裡沒有 v1.0 的裝置版本資訊"]]],
 outcomes=[(u"兩行都找到",
            [{"item": u"裝置版本與序號",
              "value": [u"EDFM10.3", u"FEDCBA9876543210"], "conds": ["0"]}], HIT),
           (u"第一行不在",
            [{"item": u"裝置版本與序號", "value": u"", "conds": ["1"]}], HIT)],
 why=[u"**兩段查找不必改程式**：`怎麼找` 那一欄是給 AI 看的文字，可以描述先後"
      u"順序。整個「先 A 再 B」寫在同一條規則裡。",
      u"「找不到 A 就不算命中」**一定要寫進 `怎麼找`** —— 不寫的話 AI 看到 B 那"
      u"一行也可能照取。程式只檢查「取到的值出自 log」，檢查不了「你有沒有先確"
      u"認 A」。",
      u"**跨規則的先後做不到。** 不能寫「K-007 只在 K-006 命中時才問」—— 所有規"
      u"則是同一次 AI 呼叫一起問的，程式裡沒有「先後」這件事。要有條件就像這樣塞"
      u"進同一條。"]),

dict(id=u"例 7", title=u"取一整個區段（程式碼、暫存器傾印）",
 log=[u"========================================================================",
      u"Dump register",
      u"  R0 : 0x00000000   R1 : 0xDEADBEEF",
      u"  R2 : 0x00000010   R3 : 0x00000000",
      u"========================================================================"],
 rows=[[u"K-007", u"暫存器傾印",
        u'找 "Dump register" 那一行，它下面到下一條 ==== 分隔線之前都算這個區段',
        u'取整個區段的原文，連換行一起，從 "Dump register" 的下一行開始到分隔線前一行為止。空白不要改',
        u"只取第一個", [], [u"失敗時的暫存器傾印：<換行><區段>"]]],
 outcomes=[(None, [{"item": u"暫存器傾印", "value": DUMP, "conds": ["0"]}], HIT)],
 why=[u"句子裡用 `<區段>` 而不是 `<取到的內容>`，差別**只在排版**：區段會被圍進"
      u" Jira 的程式碼框，框裡每一行原樣保留縮排、不加項目符號。",
      u"`{code}` 是程式加的，**不用自己在格子裡打**。Jira 的程式碼巨集開頭和結尾"
      u"都是 `{code}`。",
      u"`要取什麼` 一定要講「連換行一起」—— 不講的話 AI 只會給第一行，「取整個區"
      u"段」這件事沒有別的地方表達得出來。",
      u"多行的值**過得了「值必須出自 log」那一關**：比對時兩邊的空白都會先收齊，"
      u"換行、縮排都不會讓它被判成「log 裡找不到」。"]),

dict(id=u"例 8", title=u"一個值 + 一個區段混用",
 log=[ERR_LINE, u"Dump register",
      u"  R0 : 0x00000000   R1 : 0xDEADBEEF",
      u"  R2 : 0x00000010   R3 : 0x00000000"],
 rows=[[u"K-008", u"錯誤與現場",
        u"找 level 欄是 [ ERR ] 的那一行，以及它後面那個 Dump register 區段",
        u"取兩個值：1) [ ERR ] 那一行的錯誤訊息（不含時間戳與 level） 2) Dump register 區段的原文，連換行一起",
        u"只取第一個", [], [u"錯在 <取到的內容1>，當時的暫存器：<換行><區段2>"]]],
 outcomes=[(None, [{"item": u"錯誤與現場", "value": [ERR_VALUE, DUMP],
                    "conds": ["0"]}], HIT)],
 why=[u"`<區段N>` 和 `<取到的內容N>` **共用同一組編號**（都是 `value` 陣列的第 N"
      u" 段），差別只在排版。所以同一句話裡可以一個是普通值、一個是程式碼框。",
      u"票上一行就看完「錯在哪」加「當時的現場」，不必再去撈原始 log。",
      u"`要取什麼` 的第 2 段還是要講「連換行一起」。"]),

dict(id=u"例 9", title=u"把完整 log 的路徑帶到票上",
 log=[u"[2026/11/19 19:39:03:205000(0000:00:01:450125)] [ MSG    ] ---->Copy Result info log folder = D:\\PPS2\\logs"],
 rows=[[u"K-009", u"完整 log 位置",
        u'找含 "Copy Result info log folder" 的那一行',
        u"取等號後面到行尾的路徑，前後空白去掉",
        u"只取第一個", [], [u"<取到的內容>"]]],
 outcomes=[(None, [{"item": u"完整 log 位置",
                    "value": u"D:\\PPS2\\logs", "conds": ["0"]}], HIT)],
 why=[u"票上只有摘要，人遲早要去撈原始 log —— 那條路徑就在 log 裡，順手帶出來。",
      u"**反斜線是普通字元**，`D:\\PPS2\\logs` 不會被折斷（`\\P`、`\\l` 都不是記"
      u"號）。要換行只有 `<換行>` 一種寫法，這就是為什麼不認 `\\n`。"]),

dict(id=u"例 10", title=u"這支 pattern 是誰的、哪一版（三段值）",
 log=[u"[2026/11/19 19:39:03:220200(0000:00:01:450150)] [ MSG    ] PPS2_E21T_RDT-PPS2_E21T_RDT - Author : Wendy Lin, Version : v1.3.9(g001122334455)"],
 rows=[[u"K-010", u"pattern 來源",
        u'找含 "Author :" 且含 "Version :" 的那一行',
        u'取三個值：1) 行首那個 pattern 名（第一個減號之前） 2) "Author :" 後面到逗號前的人名 3) "Version :" 後面到左括號前的版本號',
        u"只取第一個", [],
        [u"這支 pattern 是 <取到的內容2> 的 <取到的內容3>（<取到的內容1>）"]]],
 outcomes=[(None, [{"item": u"pattern 來源",
                    "value": [u"PPS2_E21T_RDT", u"Wendy Lin", u"v1.3.9"],
                    "conds": ["0"]}], HIT)],
 why=[u"**不只兩段**，`<取到的內容N>` 要用到第幾號就取幾段。",
      u"票上直接知道這支 pattern 要找誰、是哪一版 —— 跨團隊的票最常卡在這裡。",
      u"報告 JSON 的 `value` 欄會是 `PPS2_E21T_RDT、Wendy Lin、v1.3.9`（各段用"
      u"頓號接起來），但來源檢查是**各段分開**拿去跟 log 比對的。"]),

dict(id=u"例 11", title=u"只想知道「有沒有」：某個設定沒設，跑了預設值",
 log=[u"[2026/11/19 19:37:19:001977(0000:00:00:000840)] [ WRN    ] Config key Retry_Limit not set, use default 3"],
 rows=[[u"K-011", u"Retry_Limit 設定",
        u'找含 "Config key Retry_Limit not set" 的那一行',
        u'取 "use default" 後面那個數字',
        u"只取第一個",
        [u"1. 這一條一次都沒命中。"],
        [u"0. 注意：Retry_Limit 沒有設定，用了預設值 <取到的內容>",
         u"1. Retry_Limit 有設定"]]],
 outcomes=[(u"那一行在（代表沒設定）",
            [{"item": u"Retry_Limit 設定", "value": u"3", "conds": ["0"]}], HIT),
           (u"那一行不在（代表有設定）",
            [{"item": u"Retry_Limit 設定", "value": u"", "conds": ["1"]}], MISS)],
 why=[u"**存在性檢查就是這樣寫的**：命中＝壞消息、沒命中＝好消息，和一般規則的直"
      u"覺相反，所以 `0.` 和 `1.` 的語氣要特別想一下。",
      u"這一條還是有取值（那個 `3`），因為「用了哪個預設值」是人會想知道的。真的"
      u"什麼都不想取的話，`要取什麼` 就寫「取那一行的關鍵字本身」—— 但句子裡不用"
      u" `<取到的內容>` 也行，佔位字串沒出現就不會插值。",
      u"`[ WRN ]` 的行不會讓測試失敗，所以這種提醒放在額外資訊而不是案例清單。"]),

dict(id=u"例 12", title=u"門檻判斷：跑太久才提醒",
 log=[u"[Summary]", u"Result          : FAIL", u"Total Elapsed   : 00:12:31:004000"],
 rows=[[u"K-012", u"執行時間",
        u"在最後的 [Summary] 區塊找 Total Elapsed 那一行",
        u"取冒號後面的時間字串，前後空白去掉",
        u"只取第一個",
        [u"1. 取到的時間超過 10 分鐘。"],
        [u"0. <取到的內容>",
         u"1. 注意：執行時間 <取到的內容>，比平常久"]]],
 outcomes=[(u"跑了 12 分鐘",
            [{"item": u"執行時間", "value": u"00:12:31:004000", "conds": ["1"]}], HIT),
           (u"正常時間",
            [{"item": u"執行時間", "value": u"00:00:01:450040", "conds": ["0"]}], MISS)],
 why=[u"**執行時間程式自己算得出來**（報告的 `test_result`，貼用文字開"
      u" `RESULT_SENTENCE` 就有），所以只為了印時間寫這一條是多花一次 AI 的錢。",
      u"真正只有規則做得到的是**那個門檻判斷** —— 條件在講取到的值，AI 照字面"
      u"判。所以這一條的價值在 `1.` 那句，不在 `0.`。",
      u"同理，整次過不過、失敗在哪一段、log 檔名都不必寫成規則，程式都已經給了。"]),

dict(id=u"例 13", title=u"條件多到一格塞不下：同一條佔好幾列",
 log=[u"[2026/11/19 19:37:19:220114(0000:00:00:001200)] [ MSG    ] Step 1/4  Initialize device"],
 rows=[[u"K-013", u"測試階段", u'找含 "Step " 且含 "/4" 的最後一行',
        u'取 "Step " 後面那個 N/4', u"只取第一個",
        [u"1. 取到的值是 1/4。"],
        [u"0. <取到的內容>", u"1. 卡在初始化"]],
       [u"K-013", u"", u"", u"", u"",
        [u"1. 取到的值是 4/4。"], [u"1. 四個步驟都跑完"]]],
 outcomes=[(u"停在 1/4",
            [{"item": u"測試階段", "value": u"1/4", "conds": ["1"]}], HIT),
           (u"跑到 4/4",
            [{"item": u"測試階段", "value": u"4/4", "conds": ["2"]}], MISS)],
 why=[u"`編號` 相同的列是**同一條**，續列裡留空的欄位是「同上」，各列的條件依序"
      u"接下去。這純粹是**排版用**的 —— 一格塞三四個條件會很難讀。",
      u"**配對是逐列的**，所以每一列自己的編號都從 `1.` 重新數：第二列的條件寫"
      u" `1.`、輸出也寫 `1.`，它們配的是彼此。程式再把各列接成全域的 1、2、3"
      u" —— 上面第二列那一條，AI 回的編號是 `2`。",
      u"預設輸出 `0.` **只能有一列給**，給兩次會被擋下來。",
      u"JSON 裡的條件編號是程式依序發的，格子裡寫的號只用來配對、不會外流。"]),

dict(id=u"例 15", title=u"只在某個案例成立時才印（適用案例）",
 log=[u"[2026/11/19 19:38:40:110000(0000:00:01:280000)] [ MSG    ] Retry count : 3",
      u"[2026/11/19 19:38:41:220000(0000:00:01:281000)] [ MSG    ] FW Version : 1.0.3",
      ERR_LINE],
 # 這一個範例要兩個案例才看得出差別 —— 其餘範例共用的那一份只有 CASE-003。
 cases=[[u"CASE-003", u"讀回資料不符",
         u'有 [ ERR ] 的行含 "Mismatch at LBA"。',
         u"E21T 這一支的 read retry 次數比通則少，邊界 block 容易讀錯。",
         u"先確認是不是量測誤差，再回報給 p1 的負責人。", u"PPS-1330"],
        [u"CASE-009", u"韌體版本過舊",
         u'有 [ ERR ] 的行，而且 FW Version 小於 1.1。',
         u"這一版的 read retry 次數設定錯了。",
         u"更新韌體之後重跑一次。", u"PPS-1410"]],
 rows=[[u"K-015", u"失敗的原因",
        u'找 level 欄是 [ ERR ] 的那一行',
        u'取 level 後面到行尾的字，前後空白去掉。不要帶行首的時間戳與 [ ERR ]',
        # 空的那一格用 [] 不用 ""：表格渲染把 "" 印成「（同上）」（那是給會繼承的
        # 欄位用的），而這一欄留空的意思是「一律適用」，不是同上。
        u"只取第一個", [], [u"<取到的內容>"], []],
       [u"K-016", u"建議的 retry 設定",
        u'找含 "Retry count" 的那一行',
        u'取冒號後面的數字，不要帶行首的時間戳與 [ MSG ]',
        u"只取第一個", [], [u"建議把 read retry 調到 8 次（目前 <取到的內容>）"],
        u"CASE-003"],
       [u"K-017", u"目前韌體版本",
        u'找含 "FW Version" 的那一行',
        u'取冒號後面到行尾的字，不要帶行首的時間戳與 [ MSG ]',
        u"只取第一個", [], [u"目前韌體：<取到的內容>"], u"CASE-009"]],
 outcomes=[(u"判成 CASE-003（讀回資料不符）",
            [{"item": u"失敗的原因", "value": ERR_VALUE, "conds": ["0"]},
             {"item": u"建議的 retry 設定", "value": u"3", "conds": ["0"]},
             {"item": u"目前韌體版本", "value": u"1.0.3", "conds": ["0"]}],
            HIT),
           (u"判成 CASE-009（韌體版本過舊）",
            [{"item": u"失敗的原因", "value": ERR_VALUE, "conds": ["0"]},
             {"item": u"建議的 retry 設定", "value": u"3", "conds": ["0"]},
             {"item": u"目前韌體版本", "value": u"1.0.3", "conds": ["0"]}],
            ("CASE-009", ERR_LINE))],
 why=[u"`適用案例` **留空＝一律適用**，所以舊的列一個字都不用改。填了就表示"
      u"「只有那幾個案例命中時，這一條才要出現在票上」。逗號、頓號、分號都認，"
      u"一條可以掛好幾個案例。",
      u"**上面兩份 note 的 AI 回覆是同一份** —— 三條都抓到了，值也一樣。差別只"
      u"在判成哪個案例：K-016 只在 CASE-003 出現、K-017 只在 CASE-009 出現。",
      u"所以這一欄是**印不印**，不是抓不抓。額外資訊與判定案例是同一通 prompt "
      u"裡的兩件事，要等同一份回覆回來才知道判成哪個案例 —— 過濾一定是事後的。"
      u"**它省的是票上的雜訊，不是 prompt 的大小。**",
      u"這一欄**不進 prompt**。進去的話 AI 會以為自己該判斷要不要抓，然後漏抓。",
      u"⚠️ **改了案例編號一定要回頭改這裡。** 編號和案例清單對不上時，那一條會"
      u"整條不放進 prompt（stderr 上警告一句），票上只是少一行、不會報錯。同理，"
      u"案例清單還沒寫的時候，掛了案例的規則全部不出現，只剩一律適用的那些。",
      u"AI 一個案例都沒挑中（`UNKNOWN`）時也一樣全部砍掉 —— 沒有案例成立，案例"
      u"專屬的補充就沒有意義。"]),

]

# 覆寫那一個單獨處理：它要兩頁
OVERRIDE = dict(
 id=u"例 14", title=u"通用規則 + 專屬覆寫（階層的用法）",
 log=[u"[2026/11/19 19:38:20:000000(0000:00:00:023470)] [ MSG    ] Temperature : 65 C"],
 upper=[[u"K-020", u"溫度門檻", u'找含 "Temperature :" 的那一行',
         u"取冒號後面的數字（不含單位）", u"只取第一個",
         [u"1. 取到的數字大於 70。"],
         [u"0. <取到的內容> C", u"1. 注意：溫度 <取到的內容> C，超過通則的 70 度"]]],
 rows=[[u"K-020", u"溫度門檻", u'找含 "Temperature :" 的那一行',
        u"取冒號後面的數字（不含單位）", u"只取第一個",
        [u"1. 取到的數字大於 60。"],
        [u"0. <取到的內容> C", u"1. 注意：溫度 <取到的內容> C，超過這一支的 60 度"]]],
 outcomes=[(None, [{"item": u"溫度門檻", "value": u"65", "conds": ["1"]}], HIT)],
 why=[u"同一個 `項目名稱` 在上層頁和下層頁都寫 → **深的贏**（覆蓋，不是兩筆）。"
      u"上面那份 note 用的是 60 度那一條，所以 65 度就提醒了；只有通則的話 65 度"
      u"不到 70，會印 `0.` 那句。",
      u"**要蓋就得同名，一字不差。** 名字差一個字會變成兩條規則，票上兩行（而且"
      u"兩行會互相矛盾）。",
      u"收集的時候會記一筆 `overrides`，stderr 上看得到誰蓋了誰 —— 查「為什麼門"
      u"檻不是我想的那個」就看這裡。"])


# -------------------------------------------------------------------------
# 排版
# -------------------------------------------------------------------------


HEAD = [u"編號", u"項目名稱", u"怎麼找", u"要取什麼", u"多筆處理", u"輸出條件", u"輸出"]
ONLY_CASES_COL = u"適用案例"


def table(rows):
    head = HEAD + ([ONLY_CASES_COL]
                   if any(len(row) > len(HEAD) for row in rows) else [])
    out = [u"| " + u" | ".join(head) + u" |",
           u"|" + u"---|" * len(head)]
    for row in rows:
        cells = []
        for one in row:
            if isinstance(one, list):
                cells.append(u"<br>".join(one) if one else u"（整格空白）")
            else:
                cells.append(one or u"（同上）")
        out.append(u"| " + u" | ".join(cells) + u" |")
    return u"\n".join(out)


def block(lines):
    return u"```\n%s\n```" % u"\n".join(lines)


def one(example, rows_key="rows", extra_tables=()):
    problems, _extracts, notes = load(NOTE, example[rows_key],
                                      example.get("cases") or CASES)
    if problems:
        raise SystemExit(u"%s 的表格有問題：%r" % (example["id"], problems))

    out = [u"## %s：%s" % (example["id"], example["title"]), u""]
    out += [u"### ① log 的內容", u"", block(example["log"]), u""]
    out += [u"### ② 額外資訊表格", u""]
    for title, rows in extra_tables:
        out += [u"**%s**" % title, u"", table(rows), u""]
    if extra_tables:
        out += [u"**這一頁（實際用到的那一份）**", u""]
    out += [table(example[rows_key]), u""]

    out += [u"### ③ 預期的 04_note.txt", u""]
    for label, ai_rows, (case_id, evidence) in example["outcomes"]:
        if label:
            out += [u"**%s**" % label, u""]
        out += [block(note_text(ai_rows, case_id, evidence, notes).split("\n")), u""]

    out += [u"### ④ 說明", u""]
    for line in example["why"]:
        out += [u"- %s" % line]
    out += [u""]
    return u"\n".join(out)


PREFACE = u'''# 額外資訊表格的範例集

每一個範例都是四段：**① log 的內容 → ② 額外資訊表格 → ③ 預期的 04_note.txt →
④ 說明**。

**③ 不是手寫的。** 每一個範例的 ② 都被組成 Confluence 的 storage，餵進
第 2 步的 `parse_rules()`（`problems` 必須是空的），收出來的 JSON 再交給
第 3 步組句子、第 4 步排版 —— 和真的跑一次完全同一條
路。唯一手填的是 AI 那一步（哪幾條條件成立、取到什麼值），因為那一步要連線。

每一頁的「測項說明」都用同一句，案例清單都只有一個 `CASE-003`，這樣 note 上的
`*測項說明*` 和 `*額外分析*` 兩區在所有範例裡長得一樣，差別才看得出來是額外資訊
那一區造成的。

七欄各自在回答一個問題，順序就是 AI 做事的順序：

| 欄 | 它在回答 | 誰在讀 |
|---|---|---|
| `編號` | 哪幾列是同一條（編號相同＝同一條，續列留空＝同上） | 收集腳本 |
| `項目名稱` | 這一條叫什麼 —— AI 回的 `item` 要和它一字不差 | **程式**（對不上就重問） |
| `怎麼找` | 在**哪一行** | AI |
| `要取什麼` | 那一行裡的**哪一段**（起點、終點） | AI |
| `多筆處理` | 命中好幾次時要**幾筆** | AI |
| `輸出條件` | 有哪幾種情況要分 | AI（只回成立的編號） |
| `輸出` | 每一種情況**印什麼句子** | **程式**（句子的每一個字都來自這裡） |

`怎麼找`、`要取什麼`、`多筆處理` 這三欄程式完全不讀，原樣送進 prompt 給 AI 看
—— 所以它們要寫得像**對人的指示**，而不是關鍵字。

> 表格裡的 `<br>` 代表同一格裡的**下一段**（在 Confluence 上按 enter 換段），
> 不是真的打 `<br>` 三個字。

---

'''

TAIL = u'''---

# 目前做不到的三件事

| 想做的事 | 現況 | 繞法 |
|---|---|---|
| 讓某一條在 PASS 時整條不出現 | `輸出` 的 `0.` 不能留空（程式會擋），而一條規則只要命中就至少一筆 | `0.` 寫成「本次 PASS，無異常」，或把 `怎麼找` 寫成只找 FAIL 的行 + 關掉全域的 `REPORT_MISSING` |
| pre／post 失敗時要額外資訊 | 那兩頁上只有案例清單，額外資訊屬於 main | 沒有。要支援得改程式（那兩頁加表、prompt 與報告那一區都要跟著改） |
| 跨規則的先後（B 只在 A 命中時才問） | 所有規則同一次 AI 呼叫一起問，沒有先後 | 把兩步寫進同一條規則的 `怎麼找`（見例 6） |

# 寫 `怎麼找` 和 `要取什麼` 的句型

照抄改字就好。這兩欄是給 AI 的指示，寫得像話比寫得像關鍵字有效。

| 要做的事 | 句型 |
|---|---|
| 定位一行 | `找含 "XXX" 的那一行` |
| 定位好幾行 | `找 level 欄是 [ ERR ] 的每一行` |
| 定位一段 | `找 "XXX" 那一行，它下面到下一條 ==== 分隔線之前都算這個區段` |
| 兩段查找 | `先找含 "A" 的那一行。找到了之後，再往下找第一行含 "B" 的那一行。找不到第一行就整條不算命中` |
| 取到行尾 | `取冒號後面到行尾的字，前後空白去掉` |
| 取到某個字之前 | `取 "Branch :" 後面到左括號前的分支名` |
| 取好幾個值 | `取兩個值，依這個順序：1) … 2) …` |
| 取一整段 | `取整個區段的原文，連換行一起` |
| 排除雜訊 | `不要帶行首的時間戳與 [ MSG ]` |

每一條都值得加一句「不要帶行首的時間戳與 `[ MSG ]`」—— 這份 log 每一行都有那兩
樣東西，而它們**是 log 裡真實存在的字串**，AI 把它們帶進值裡也過得了來源檢查。
'''


def main():
    parts = [PREFACE]
    for example in EXAMPLES:
        parts.append(one(example))
        parts.append(u"---\n")
    parts.append(one(OVERRIDE,
                     extra_tables=[(u"上層頁（通則，例如 E27T 那一層）",
                                    OVERRIDE["upper"])]))
    parts.append(u"")
    parts.append(TAIL)
    text = u"\n".join(parts)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "example_page.md")
    io.open(out, "w", encoding="utf-8").write(text)
    print(len(text.splitlines()), u"行")


if __name__ == "__main__":
    main()
