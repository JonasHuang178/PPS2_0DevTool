#!/usr/bin/env python3
"""把一份 PPS log 切段並印出來，供人眼確認。

這**不是**工具執行時會用到的東西，也不是 Qt 走的路徑 —— 它是開發與驗證用的
命令列外殼，包著 `scripts/script_utils/pps_log_utils.py`：

    python3 tools/pps_log.py test.log            切段摘要
    python3 tools/pps_log.py test.log --json     完整的 JSON
    python3 tools/pps_log.py test.log --lines    摘要 + 每段的前後幾行

拿到一份新的 log、或懷疑邊界切錯時，第一件事就是跑這支看行號對不對。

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

    print("  找到 %d 個欄位" % doc["found"])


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


def main():
    parser = argparse.ArgumentParser(
        description="把一份 PPS log 切段並印出來（開發與驗證用）")
    parser.add_argument("log_path", help="要解析的 log 檔案")
    parser.add_argument("--json", action="store_true",
                        help="印出完整的 JSON，而不是摘要")
    parser.add_argument("--lines", action="store_true",
                        help="摘要之後，再印出每一段的前後幾行，核對邊界")
    parser.add_argument("--context", type=int, default=3,
                        help="搭配 --lines：每段頭尾各印幾行（預設 3）")
    args = parser.parse_args()

    try:
        doc = pps_log_utils.parse_file(args.log_path)
    except pps_log_utils.PpsLogError as exc:
        # 這支是給人用的，所以直接印一行話就結束，不丟 traceback 出來。
        print("錯誤：%s" % exc, file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(doc, indent=2, ensure_ascii=False))
        return 0

    _print_summary(doc, args.log_path)

    if args.lines:
        _print_lines(doc, args.log_path, args.context)

    # 中斷不是這支程式的錯誤，所以結束碼仍然是 0 —— 要在 CI 裡判定的話
    # 讀 JSON 的 truncated_at，不要靠結束碼。
    return 0


if __name__ == "__main__":
    sys.exit(main())
