#!/usr/bin/env python3
"""把一份 PPS log 切段並印出來，供人眼確認。

這**不是**工具執行時會用到的東西，也不是 Qt 走的路徑 —— 它是開發與驗證用的
命令列外殼，包著 `scripts/script_utils/pps_log_utils.py`：

    python3 tools/show_log.py test.log            切段摘要
    python3 tools/show_log.py test.log --json     完整的 JSON
    python3 tools/show_log.py test.log --lines    摘要 + 每段的前後幾行
    python3 tools/show_log.py test.log --markers  找出長得像邊界的每一行

拿到一份新的 log、或懷疑邊界切錯時，第一件事就是跑這支看行號對不對。

`--json --text` 多帶每一段的原始行。那一份是**自足**的 —— 分析那一步不必再回頭
讀 log 檔 —— 而它就是分析流程的**第一步**（見 tools/README.md 第 1 節）：

    python3 tools/show_log.py mylog.log --json --text > 01_log.json
    python3 tools/make_report.py --log-json 01_log.json -o 03_report.json

兩步之間只傳 JSON，解析 log 的規則就只有這一支（和它底下的 pps_log_utils.py）
在碰 —— 分析那一支看到的是已經切好的段落，不是一份它得自己再猜一次的文字。
log 的版面改了只要動一邊。

為什麼不把這段 CLI 寫進那兩個檔案裡（兩條都是 AUTHORING 的硬性規則）：

  script_utils/pps_log_utils.py   共用模組不准印 stdout（3.8 第 1 條）。
                                  直接執行它還會因為自己的目錄被放進
                                  sys.path 而匯不到 script_utils。
  log_info/log_info_parse.py      入口腳本不准有自訂的命令列旗標或位置參數
                                  （禁止清單）。Qt 不會傳它們，加了之後
                                  命令列與 Qt 兩條路徑的行為就分岔了，而
                                  分岔的那一半沒有人在測。

所以 CLI 住在 tools/，與 make_app_icon.py 同一類：開發用，不參與建置、
不參與執行。
"""

import argparse
import json
import os
import sys

# 共用模組在 scripts/ 底下。這支不在那棵樹裡，所以自己把路徑接上。
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "scripts"))

from script_utils import logger
from script_utils import pps_log_utils


# 某一段整段沒出現時，最可能的原因。只是提示，不是判斷 —— 真正的原因要看
# 上一段的判定，而那一欄就印在同一張表上。
SKIP_HINTS = {
    "main": "pre 判定 FAIL 時不會跑 pattern，所以沒有 `----> Run Pattern....`",
    "post": "連收尾都沒跑到；通常是工具自己掛掉或被中斷",
}


def _print_summary(doc, path):
    print("%s  %d 行" % (path, doc["source"]["line_count"]))
    print("")
    print("  %-11s %-10s %-14s %7s %7s %6s"
          % ("section", "present", "lines", "行數", "entry", "判定"))
    print("  " + "-" * 62)

    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]

        if not section["present"]:
            state = "-"
            lines = "-"
        elif section["lines"] is None:
            # 有這一段，但一行都沒有：結束標記就落在它的第一行，而那一行
            # 屬於下一段（EXCLUSIVE）。
            state = "yes"
            lines = "（空）"
        elif section["complete"]:
            state = "yes"
            lines = "%d - %d" % tuple(section["lines"])
        else:
            # 有這一段，但沒找到它的結束標記 —— 檔案在這裡斷掉。
            state = "yes"
            lines = "%d - %d *" % tuple(section["lines"])

        print("  %-11s %-10s %-14s %7s %7s %6s"
              % (name, state, lines,
                 section["line_count"],
                 section.get("entry_count", "-"),
                 section.get("verdict", "") or "-"))

        # post 底下四個小區域縮排列出來。
        for region_name, region in (section.get("regions") or {}).items():
            if not region["present"]:
                region_lines = "-"
            elif region["lines"] is None:
                region_lines = "（空）"
            else:
                region_lines = "%d - %d%s" % (region["lines"][0],
                                              region["lines"][1],
                                              "" if region["complete"] else " *")
            extra = " ".join("%s=%s" % (key, region[key])
                             for key in ("value", "folder", "file")
                             if key in region)
            # 小區域自己一種格式，不硬塞進上面那張表的欄位 —— 名稱比
            # 區段長，硬塞會被截掉，而截掉的名字看不出是哪一個。
            print("    └ %-22s %-14s %4s 行  %-5s %s"
                  % (region_name,
                     region_lines,
                     region["line_count"],
                     region.get("verdict", "") or "-",
                     extra))

    print("")
    skipped = doc.get("skipped_sections") or []
    if doc["truncated_at"] is None:
        if skipped:
            # 「整段沒跑到」不是壞檔案：pre 判定 FAIL 的時候本來就不會有
            # main。報成中斷的話，使用者會去找一份其實好端端的 log 的毛病。
            print("  log 完整，但這幾段整段沒跑到：%s" % "、".join(skipped))
            for name in skipped:
                hint = SKIP_HINTS.get(name)
                if hint:
                    print("    %s：%s" % (name, hint))
        else:
            print("  五段完整")
    else:
        print("  * log 在 %s 中斷（沒找到它的結束標記）" % doc["truncated_at"])
        print("    → 用 --markers 看檔案裡長得像邊界的行差在哪裡")
        if skipped:
            print("  另外這幾段整段沒跑到：%s" % "、".join(skipped))

    print("  找到 %d 個欄位" % doc["found"])

    gaps = doc.get("gaps") or []
    if gaps:
        print("")
        print("  不屬於任何區段的行：")
        for gap in gaps:
            print("    第 %d - %d 行（%d 行），在 %s 與 %s 之間"
                  % (gap["lines"][0], gap["lines"][1], gap["line_count"],
                     gap["after"] or "檔案開頭", gap["before"]))

    print("")
    _print_test_result(doc["test_result"])


def _print_test_result(result):
    """印出 post 末尾結果區塊裡的判定與執行時間。"""
    print("  測試結果")
    if not result["present"]:
        print("    （找不到結果區塊：post 的最後一行不是分隔線，"
              "或它後面沒有另一條）")
        return

    print("    行號     : %d - %d" % tuple(result["lines"]))
    print("    判定     : %s" % (result["verdict_text"] or "（找不到）"))

    if result["pattern_name_line"]:
        print("    Pattern  : %s" % (result["pattern_name"] or "（拆不出來）"))
        print("    Category : %s" % (result["pattern_category"] or "（拆不出來）"))
        print("    （原文）  : %s" % result["pattern_name_line"])
    else:
        print("    Pattern  : （判定那一行後面沒有下一行）")

    if result["start_time"]:
        print("    開始     : %s" % result["start_time"])
        print("    結束     : %s" % result["end_time"])
    else:
        print("    時間     : （找不到 Time : 開始 -> 結束 這一行）")

    if result["duration"]:
        print("    執行時間 : %s（%g 秒）"
              % (result["duration"], result["duration_seconds"]))
    elif result["start_time"]:
        # 有原文卻算不出來 —— 時間格式和 TIME_FORMAT 對不上。
        print("    執行時間 : （算不出來，時間格式應為 %s）"
              % pps_log_utils.TIME_FORMAT)


def _print_lines(doc, path, context):
    """印出每一段的前後幾行，用來核對邊界切在哪一行。"""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        lines = handle.read().splitlines()

    for name in pps_log_utils.SECTION_ORDER:
        section = doc["sections"][name]
        print("")
        print("--- %s ---" % name)

        if not section["present"]:
            print("  （不存在）")
            continue

        if section["lines"] is None:
            print("  （空：結束標記就在它的第一行，而那一行屬於下一段）")
            continue

        start, end = section["lines"]
        numbers = list(range(start, end + 1))

        # 中間省略：只看頭尾就夠了，邊界永遠在頭尾。
        if len(numbers) > context * 2:
            shown = numbers[:context] + [None] + numbers[-context:]
        else:
            shown = numbers

        for number in shown:
            if number is None:
                print("      …（省略 %d 行）" % (len(numbers) - context * 2))
            else:
                print("  %5d  %s" % (number, lines[number - 1]))


def _print_markers(doc, path):
    """印出所有「長得像邊界」的行，並指出它與期望的字串差在哪裡。

    某一段切不開時，原因幾乎都是標記字串與寫死的那一個不完全相同 ——
    多一個空白、少一個點、大小寫不同、`=` 不是 72 個。這些差異肉眼看一行
    log 是看不出來的，所以這裡印 repr（看得到空白與不可見字元）並直接比對。
    """
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        lines = handle.read().splitlines()

    expected = {}
    for marker, label in (
            (pps_log_utils.MARKER_START_TEST,     "pre 的第一行"),
            (pps_log_utils.MARKER_RUN_PATTERN,    "main 的第一行"),
            (pps_log_utils.MARKER_EXIT_TEST,      "Exit Test 的第一行"),
            (pps_log_utils.MARKER_CREATE_SERVER,  "Create Server Result 的第一行")):
        if marker == pps_log_utils.MARKER_EXIT_TEST:
            # Exit Test 的開頭同時是 post 的開頭；它的結尾只結束這個小區域，
            # post 要到分隔線才結束。標錯的話會讓人以為 post 切在這裡。
            label = "Exit Test 的第一行（也是 post 的第一行）"
        expected[marker] = label
        for suffix in pps_log_utils.VERDICT_SUFFIXES:
            base = label.split("（")[0].replace("第一行", "最後一行")
            expected[marker + suffix] = "%s（判定 %s）" % (base, suffix.upper())
    expected[pps_log_utils.MARKER_PATTERN_RESULT] = "Pattern Result（這一行就是整段）"
    expected[pps_log_utils.MARKER_COPY_RESULT] = "Copy Result 的第一行"

    print("")
    print("期望的邊界：")
    for text, label in sorted(expected.items(), key=lambda pair: pair[1]):
        print("  %-34s %r" % (label, text))
    print("  %-34s %d 個 '='；**不決定區段邊界**，只有結果區塊是靠它夾出來的"
          % ("分隔線", len(pps_log_utils.SEPARATOR)))

    # 結果區塊實際夾在哪兩行之間（可能找不到）。
    block_open = block_close = None
    result = doc["test_result"]
    if result["present"]:
        block_open = result["lines"][0] - 1
        block_close = result["lines"][1] + 1

    print("")
    print("檔案裡長得像邊界的行：")

    hits = 0
    separators = 0
    for number, line in enumerate(lines, 1):
        entry = pps_log_utils.parse_entry(line)
        message = entry["message"] if entry else line
        stripped = message.strip()

        is_arrow = "---->" in stripped or "--->" in stripped
        is_equals = stripped and set(stripped) == set("=")
        if not (is_arrow or is_equals):
            continue

        hits += 1

        if is_equals:
            if stripped == pps_log_utils.SEPARATOR:
                separators += 1
                # 分隔線要數第幾條，因為 front_info 自己內含兩條。只說
                # 「相符」的話，看不出來它是不是**該**結束某一段的那一條。
                # 分隔線不再決定區段邊界，所以不照序號給角色；只標出
                # 實際夾住結果區塊的那兩條。
                role = ""
                if number == block_open:
                    role += "（結果區塊的開頭）"
                elif number == block_close:
                    role += "（結果區塊的結尾）"
                verdict = "相符：第 %d 條%s" % (separators, role)
            else:
                verdict = ("不符：%d 個 '='，期望 %d 個"
                           % (len(stripped), len(pps_log_utils.SEPARATOR)))
            shown = "%d 個 '='" % len(stripped)
        elif stripped in expected:
            verdict = "相符（%s）" % expected[stripped]
            shown = repr(message)
        elif stripped.startswith(pps_log_utils.MARKER_PATTERN_RESULT):
            verdict = "相符（%s）" % expected[pps_log_utils.MARKER_PATTERN_RESULT]
            shown = repr(message)
        elif stripped.startswith(pps_log_utils.MARKER_COPY_RESULT):
            verdict = "相符（%s）" % expected[pps_log_utils.MARKER_COPY_RESULT]
            shown = repr(message)
        else:
            verdict = "不符：沒有任何一個期望的字串與它一字不差"
            shown = repr(message)

        print("  第 %d 行  %s" % (number, shown))
        print("           → %s" % verdict)
        if entry is None and line.lstrip().startswith("["):
            # 看起來想當 entry（以 [ 開頭）卻沒被認出來：timestamp 的格式與
            # ENTRY_RE 對不上，比對到的是「整行」而不是 message —— 那本身
            # 就是切不開的原因，而且從輸出上看不出來，所以明講。
            #
            # 不以 [ 開頭的行不印這一句：front_info 裡的分隔線本來就沒有
            # timestamp，對它說「沒被認成 entry」是雜訊。
            print("           → 這一行以 [ 開頭卻沒被認成帶 timestamp 的"
                  "格式，所以比對的是整行")
            print("           → 整行：%r" % line)

    if not hits:
        print("  （一行都沒有：這份 log 裡沒有 '---->' 也沒有整行的 '='）")
    elif separators < 4:
        print("")
        print("  只有 %d 條符合的分隔線。分隔線**不再決定區段邊界**（邊界是"
              "階段標記），但 post 之後至少要有一條才找得到結果區塊"
              % separators)
    elif block_open is None:
        print("")
        print("  找不到結果區塊：post 之後沒有 [Test Pass ] / [Test Fail ]，"
              "或它上下沒有分隔線夾住")
    print("")


def main_log():
    parser = argparse.ArgumentParser(
        description="把一份 PPS log 切段並印出來（開發與驗證用）")
    parser.add_argument("log_path", help="要解析的 log 檔案")
    parser.add_argument("--json", action="store_true",
                        help="印出完整的 JSON，而不是摘要")
    parser.add_argument("--text", action="store_true",
                        help="搭配 --json：每一段多帶 text（那一段的原始行）。"
                             "make_report.py --log-json 吃的就是這一份")
    parser.add_argument("--lines", action="store_true",
                        help="摘要之後，再印出每一段的前後幾行，核對邊界")
    parser.add_argument("--markers", action="store_true",
                        help="找出長得像邊界的每一行，並指出差在哪裡"
                             "（某一段切不開時跑這個）")
    parser.add_argument("--context", type=int, default=3,
                        help="搭配 --lines：每段頭尾各印幾行（預設 3）")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    try:
        # include_lines 只在 --json 時有意義 —— 摘要／--lines／--markers 都是
        # 自己回頭讀檔的，不看 doc 裡的 text。帶著跑也沒壞處，只是白佔記憶體。
        doc = pps_log_utils.parse_file(args.log_path,
                                       include_lines=args.text and args.json)
    except pps_log_utils.PpsLogError as exc:
        # 這支是給人用的，所以直接印一行話就結束，不丟 traceback 出來。
        logger.error("錯誤：%s" % exc)
        return 1

    if args.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0

    _print_summary(doc, args.log_path)

    if args.markers:
        _print_markers(doc, args.log_path)

    if args.lines:
        _print_lines(doc, args.log_path, args.context)

    # 中斷不是這支程式的錯誤，所以結束碼仍然是 0 —— 要在 CI 裡判定的話
    # 讀 JSON 的 truncated_at，不要靠結束碼。
    return 0


if __name__ == "__main__":
    sys.exit(main_log())
