#!/usr/bin/env python3
"""把 log_analyze_confluence.py 產生的報告 JSON，讀成一段可以往別處貼的文字。

輸入是那支的 -o 寫出來的檔案（見它的檔頭）。輸出是純文字，版面是：

    [Append Note]
    本測項是一個測試 device 是否正常運作的基本功能測試。

    - p1 的測試模式為 `debug mode`
    - 韌體版本是 1.4.2

    - CASE-001 測試案例失敗（p1）
      根本原因：p1 這一支的測項條件比通則嚴，實際值差一個 LSB 就算失敗。
      處理方式：先確認是不是量測誤差，再回報給 p1 的負責人。
      判定依據：[ERROR] device not responding after 3 retries

    開頭那一行（OPENING）  → 測項說明原文  →  關鍵訊息一條一行  →  判定案例

怎麼跑：

    python tools/report_summary.py report.json
    python tools/report_summary.py report.json -o summary.txt
    python tools/report_summary.py            # 用設定區的 REPORT_JSON

和報告 JSON 裡那個 "report" 欄位的差別：那是給人在終端機上看的，有 [關鍵訊息]
這種標頭、有筆數；這一支組的是**往別處貼的那一份**，開頭是自己的標記、沒有筆數。
兩者的資料來源同一份，所以不會對不起來。

要調的只有下面設定區。**所有文字都在那裡**，這支的程式碼只負責把值塞進去、決定
哪幾行要出現 —— 想改一個字不必動邏輯。
"""

import argparse
import json
import os
import sys


# ===========================================================================
# 設定區：版面與句子樣板
#
# {佔位字串} 會被換成值。打錯名字不會壞掉，會直接告訴你哪個樣板錯、可用的有哪些。
# 不想要某一行，就把它設成空字串 "" —— 那一行整個不出現。
#
# 版面是「開頭 → 測項說明 → 關鍵訊息一條一行 → 判定案例」，每一區之間空一行。
# ===========================================================================

# 最上面那一行。預設是給人往別的地方貼的標記，想改成別的字就改這裡。
OPENING = "[Append Note]"

# 開頭可以用 {log_name}（log 的檔名，不含路徑）。OPENING 現在沒有用到它，
# 但留著 —— 哪天想寫成 "[Append Note] {log_name}" 直接加就行。
# JSON 裡沒有 log 這個鍵時 {log_name} 用這個字。
UNKNOWN_LOG_NAME = "log"

# 規則是從哪來的。想多一行就填，例如 "規則來源：{rules_source}"。
RULES_SENTENCE = ""
RULES_BASENAME = True          # True 只印檔名，False 印完整路徑


# --- 測項說明 -------------------------------------------------------------
# 直接用 Confluence 上「測項說明」那一段的原文，標點照它自己的。
NOTE_SENTENCE = "{note}"
# 有好幾份說明時（路徑停在中間層，底下有好幾個測項）才標出自哪一頁。
NOTE_WITH_SOURCE = "{source}：{note}"
# 一份說明有好幾段時，段落之間怎麼接。
NOTE_PARAGRAPH_JOIN = "\n"


# --- 關鍵訊息：一條一行 ---------------------------------------------------
# 清單前面要不要一行標題。想要就填，例如 "關鍵訊息："。
EXTRACT_LEAD = ""
# 每一條長什麼樣。可以用 {index}（從 1 開始）、{text}、{item}、{value}。
# 想要編號就改成 "{index}. {text}"。
EXTRACT_ITEM = "- {text}"
# 一條都沒有時印什麼。不想印就設成 ""。
EXTRACT_NONE = "- （沒有抓到關鍵訊息）"


# --- 判定案例：一個案例一塊 -----------------------------------------------
# 清單前面要不要一行標題。
VERDICT_LEAD = ""
# 一個案例最多四行，欄位是空的那一行就不出現。
# 可以用 {index}、{case_id}、{case_name}、{root_cause}、{action}、{evidence}。
VERDICT_NAME = "- {case_id} {case_name}"
VERDICT_CAUSE = "  根本原因：{root_cause}"
VERDICT_ACTION = "  處理方式：{action}"
VERDICT_EVIDENCE = "  判定依據：{evidence}"
# 命中好幾個案例時，要不要在清單前面先講幾個。例如 "命中 {count} 個案例："。
VERDICT_MANY_LEAD = ""
# 案例與案例之間要不要空一行。
VERDICT_BLANK_BETWEEN = False
# 一個都沒命中時印什麼。
VERDICT_NONE = "- （沒有命中任何已知案例）"


# --- 版面 -----------------------------------------------------------------
# 最後面要不要加一行。
CLOSING = ""

# 同一區裡每一行之間怎麼接。這個版面是一行一條，所以是換行。
SENTENCE_JOIN = "\n"

# True：區與區之間空一行（這個版面要的）。False：全部黏成一整段。
PARAGRAPHS = True
PARAGRAPH_JOIN = "\n\n"

# 要不要把值尾巴的標點去掉。
#
# **現在的樣板都以 {佔位字串} 結尾**，值後面沒有東西了，所以標點要照資料自己的 ——
# 去掉反而把人家寫的句號吃掉。設成 True 只有在你把樣板改成
# 「根本原因是{root_cause}。」這種「值在中間、標點由樣板給」的寫法時才對，
# 不然會變成兩個句號。
STRIP_TAIL_MARKS = False
TAIL_MARKS = "。．.，,、；;：: \t\u3000"

# 沒給 JSON 路徑時讀哪一份。相對於這個檔案所在的資料夾（tools/），
# 和 log_analyze_confluence.py 的 REPORT_JSON 一致。
REPORT_JSON = "report.json"

# ===========================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))


def _fill(template, name, **values):
    """把值塞進樣板。樣板打錯字時講清楚是哪一個、可以用什麼。"""
    try:
        return template.format(**values)
    except KeyError as exc:
        raise ValueError(
            "樣板 %s 裡的 {%s} 不是可用的佔位字串，可用的有：%s"
            % (name, exc.args[0], "、".join(sorted(values))))
    except IndexError:
        raise ValueError("樣板 %s 裡有單獨的大括號，要印大括號本身請寫 {{ 或 }}"
                         % name)


def clean(value):
    """去掉頭尾空白。要不要連標點一起去掉看 STRIP_TAIL_MARKS（預設不去）。"""
    text = str(value or "").strip()
    if STRIP_TAIL_MARKS:
        text = text.rstrip(TAIL_MARKS)
    return text


def note_lines(notes):
    """測項說明。原文照用 —— 標點是人家在 Confluence 上寫的，不要替他改。

    只有一份就不標來源：整份報告就是在講那一個測項，標了是雜訊。好幾份的時候
    不標才是問題，因為「這段在講哪個測項」會沒有答案。
    """
    out = []
    for one in notes:
        text = clean(one.get("text"))
        if not text:
            continue
        pieces = [piece.strip() for piece in text.split("\n") if piece.strip()]
        text = NOTE_PARAGRAPH_JOIN.join(pieces)
        source = clean(one.get("source"))
        if len(notes) > 1 and source and NOTE_WITH_SOURCE:
            out.append(_fill(NOTE_WITH_SOURCE, "NOTE_WITH_SOURCE",
                             note=text, source=source))
        elif NOTE_SENTENCE:
            out.append(_fill(NOTE_SENTENCE, "NOTE_SENTENCE", note=text))
    return out


def extract_lines(extracts):
    """關鍵訊息，一條一行。"""
    items = []
    for row in extracts:
        text = clean(row.get("text"))
        if not text:
            continue
        items.append(_fill(EXTRACT_ITEM, "EXTRACT_ITEM",
                           index=len(items) + 1,
                           text=text,
                           item=clean(row.get("item")),
                           value=clean(row.get("value"))))

    if not items:
        return [EXTRACT_NONE] if EXTRACT_NONE else []

    return ([EXTRACT_LEAD] if EXTRACT_LEAD else []) + items


def verdict_lines(verdict):
    """判定案例，一個案例一塊。

    欄位是空的那一行就不出現 —— 不會留下「根本原因：」這種只有標籤的殘行。
    """
    if not verdict:
        return [VERDICT_NONE] if VERDICT_NONE else []

    out = []
    if VERDICT_LEAD:
        out.append(VERDICT_LEAD)
    if len(verdict) > 1 and VERDICT_MANY_LEAD:
        out.append(_fill(VERDICT_MANY_LEAD, "VERDICT_MANY_LEAD",
                         count=len(verdict)))

    rows = (
        (VERDICT_NAME, "VERDICT_NAME", ("case_id", "case_name")),
        (VERDICT_CAUSE, "VERDICT_CAUSE", ("root_cause",)),
        (VERDICT_ACTION, "VERDICT_ACTION", ("action",)),
        (VERDICT_EVIDENCE, "VERDICT_EVIDENCE", ("evidence",)),
    )

    for index, row in enumerate(verdict):
        if index and VERDICT_BLANK_BETWEEN:
            out.append("")
        values = {key: clean(row.get(key)) for key in
                  ("case_id", "case_name", "root_cause", "action", "evidence")}
        values["index"] = index + 1
        for template, name, needed in rows:
            if not template:
                continue
            # 缺一半的欄位（AI 只回了編號、查表沒查到）不要印出半句話。
            if not all(values.get(key) for key in needed):
                continue
            out.append(_fill(template, name, **values))
    return out


def build_paragraphs(report):
    """組出一到多區。回的是字串陣列，每個元素是一區。"""
    log_name = os.path.basename(clean(report.get("log"))) or UNKNOWN_LOG_NAME

    head = []
    if OPENING:
        head.append(_fill(OPENING, "OPENING", log_name=log_name))
    if RULES_SENTENCE:
        source = clean(report.get("rules_source"))
        head.append(_fill(RULES_SENTENCE, "RULES_SENTENCE",
                          rules_source=os.path.basename(source)
                          if RULES_BASENAME else source))

    groups = [
        head + note_lines(report.get("notes") or []),
        extract_lines(report.get("extracts") or []),
        verdict_lines(report.get("verdict") or []),
        [CLOSING] if CLOSING else [],
    ]

    return [SENTENCE_JOIN.join(one) for one in groups if one]


def build_text(report):
    """組出最後要輸出的那一段。"""
    paragraphs = build_paragraphs(report)
    if PARAGRAPHS:
        return PARAGRAPH_JOIN.join(paragraphs)
    return SENTENCE_JOIN.join(paragraphs)


def load_report(path):
    """讀報告 JSON。讀不到或形狀不對就講清楚是哪一種，不要只丟一個堆疊。"""
    if not os.path.isfile(path):
        raise SystemExit("找不到報告 JSON：%s\n"
                         "（那是 log_analyze_confluence.py 加 -o 寫出來的檔案）"
                         % path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
    except ValueError as exc:
        raise SystemExit("報告 JSON 壞掉了（%s）：%s" % (path, exc))

    if not isinstance(report, dict):
        raise SystemExit("報告 JSON 的最外層應該是一個物件，拿到的是 %s"
                         % type(report).__name__)

    # 認不認得這份檔案，看的是 "verdict" 或 "report" —— **不能看 "extracts"**：
    # rules.json 裡也有一個叫 extracts 的鍵（那是規則，不是抓到的訊息），拿它當
    # 依據的話，餵錯檔案會安靜地輸出「沒有抓到任何關鍵訊息」，而那句話讀起來
    # 完全合理，看不出是餵錯了。
    if not any(key in report for key in ("verdict", "report")):
        if "cases" in report:
            raise SystemExit(
                "%s 是 rules.json（規則），不是報告 JSON。\n"
                "報告是 log_analyze_confluence.py 加 -o 寫出來的那一份。" % path)
        raise SystemExit(
            "%s 看起來不是 log_analyze_confluence.py 的報告 JSON"
            "（找不到 verdict 或 report 這兩個鍵）。" % path)

    # extracts／verdict 是空的就當「什麼都沒抓到」，那有話可說，不算錯。
    return report


def input_path(from_argv):
    """命令列給的相對於你下指令的位置；設定區的相對於 tools/。"""
    if from_argv:
        return from_argv
    configured = (REPORT_JSON or "").strip()
    if not configured:
        raise SystemExit("沒給 JSON 路徑，設定區的 REPORT_JSON 也是空的")
    if os.path.isabs(configured):
        return configured
    return os.path.join(_HERE, configured)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(
        description="把 log_analyze_confluence.py 的報告 JSON 讀成一段白話",
        epilog="例：%(prog)s report.json -o summary.txt")
    parser.add_argument("report", nargs="?", metavar="報告 JSON",
                        help="log_analyze_confluence.py 加 -o 寫出來的檔案；"
                             "不給就用設定區的 REPORT_JSON")
    parser.add_argument("-o", "--out", metavar="檔案",
                        help="把這段話寫成純文字檔；不給就只印在畫面上")
    args = parser.parse_args()

    path = input_path(args.report)
    report = load_report(path)

    try:
        text = build_text(report)
    except ValueError as exc:
        print("句子樣板有問題：%s" % exc, file=sys.stderr)
        return 1

    if not text.strip():
        print("組出來是空的 —— 設定區的樣板是不是全被設成空字串了？",
              file=sys.stderr)
        return 1

    print(text)

    if args.out:
        folder = os.path.dirname(args.out)
        if folder and not os.path.isdir(folder):
            try:
                os.makedirs(folder)
            except (IOError, OSError) as exc:
                print("⚠️ 建不出資料夾 %s（%s），沒寫成檔案"
                      % (folder, getattr(exc, "strerror", exc)), file=sys.stderr)
                return 0
        try:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text + "\n")
        except (IOError, OSError) as exc:
            print("⚠️ 寫不進 %s（%s），沒寫成檔案"
                  % (args.out, getattr(exc, "strerror", exc)), file=sys.stderr)
            return 0
        print("寫出 : %s（%d 字）" % (args.out, len(text)), file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
