#!/usr/bin/env python3
"""把一份 PPS log 切段並印出來，供人眼確認。

這**不是**工具執行時會用到的東西，也不是 Qt 走的路徑 —— 它是開發與驗證用的
命令列外殼，包著 `scripts/script_utils/pps_log_utils.py`：

    python3 tools/pps_log.py test.log            切段摘要
    python3 tools/pps_log.py test.log --json     完整的 JSON
    python3 tools/pps_log.py test.log --lines    摘要 + 每段的前後幾行
    python3 tools/pps_log.py test.log --markers  找出長得像邊界的每一行

拿到一份新的 log、或懷疑邊界切錯時，第一件事就是跑這支看行號對不對。

`--json --text` 多帶每一段的原始行。那一份是**自足**的 —— 分析那一步不必再回頭
讀 log 檔 —— 而它就是分析流程的**第一步**（見 tools/README.md 第 1 節）：

    python3 tools/pps_log.py mylog.log --json --text > log.json
    python3 tools/analyze_log.py --log-json log.json -o report.json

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

from script_utils import pps_log_utils


def _print_summary(doc, path):
    print("%s  %d 行" % (path, doc["source"]["line_count"]))
    print("")
    print("  %-11s %-10s %-14s %7s %7s"
          % ("section", "present", "lines", "行數", "entry"))
    print("  " + "-" * 54)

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

        print("  %-11s %-10s %-14s %7s %7s"
              % (name, state, lines,
                 section["line_count"],
                 section.get("entry_count", "-")))

    print("")
    if doc["truncated_at"] is None:
        print("  五段完整")
    else:
        print("  * log 在 %s 中斷（沒找到它的結束標記）" % doc["truncated_at"])
        print("    → 用 --markers 看檔案裡長得像邊界的行差在哪裡")

    print("  找到 %d 個欄位" % doc["found"])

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

    expected = {
        pps_log_utils.MARKER_RUN_PATTERN: "main 的第一行",
        pps_log_utils.MARKER_EXIT_TEST:   "main 的最後一行",
    }

    print("")
    print("期望的邊界：")
    for text, label in expected.items():
        print("  %-18s %r" % (label, text))
    print("  %-18s %d 個 '='；第 3 條結束 front_info，第 4 條結束 post。"
          "之後有幾條不固定 —— 結果區塊是靠判定那一行找的，不是數第幾條"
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
                # 前 4 條的角色是固定的；之後哪一條夾住結果區塊，照
                # 實際找到的位置標，不照序號猜。
                role = {3: "（結束 front_info）",
                        4: "（結束 post）"}.get(separators, "")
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
        print("  只有 %d 條符合的分隔線；至少要有 4 條"
              "（front_info 內含 2 條、第 3 條結束它、第 4 條結束 post）"
              % separators)
    elif block_open is None:
        print("")
        print("  找不到結果區塊：post 之後沒有 [Test Pass ] / [Test Fail ]，"
              "或它上下沒有分隔線夾住")
    print("")


def main():
    parser = argparse.ArgumentParser(
        description="把一份 PPS log 切段並印出來（開發與驗證用）")
    parser.add_argument("log_path", help="要解析的 log 檔案")
    parser.add_argument("--json", action="store_true",
                        help="印出完整的 JSON，而不是摘要")
    parser.add_argument("--text", action="store_true",
                        help="搭配 --json：每一段多帶 text（那一段的原始行）。"
                             "analyze_log.py --log-json 吃的就是這一份")
    parser.add_argument("--lines", action="store_true",
                        help="摘要之後，再印出每一段的前後幾行，核對邊界")
    parser.add_argument("--markers", action="store_true",
                        help="找出長得像邊界的每一行，並指出差在哪裡"
                             "（某一段切不開時跑這個）")
    parser.add_argument("--context", type=int, default=3,
                        help="搭配 --lines：每段頭尾各印幾行（預設 3）")
    args = parser.parse_args()

    try:
        # include_lines 只在 --json 時有意義 —— 摘要／--lines／--markers 都是
        # 自己回頭讀檔的，不看 doc 裡的 text。帶著跑也沒壞處，只是白佔記憶體。
        doc = pps_log_utils.parse_file(args.log_path,
                                       include_lines=args.text and args.json)
    except pps_log_utils.PpsLogError as exc:
        # 這支是給人用的，所以直接印一行話就結束，不丟 traceback 出來。
        print("錯誤：%s" % exc, file=sys.stderr)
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
    sys.exit(main())
