#!/usr/bin/env python3
"""一個 log，三步跑完：收規則 → 分析 → 組成貼上用的文字。

這一支自己不做事，它只是照順序呼叫另外三支，把產出接給下一步：

    1. collect_rules_from_confluence.py --all   →  rules.json
    2. analyze_log.py <log> --rules rules.json  →  report.json
    3. format_report_note.py report.json        →  note.txt

用法：

    python tools/run_all.py mylog.log
    python tools/run_all.py mylog.log --out-dir ./out
    python tools/run_all.py mylog.log --demo          # 不連線，用內建的假頁面
    python tools/run_all.py mylog.log --skip-collect  # 用現成的 rules.json
    python tools/run_all.py mylog.log --phase pre     # 指定判哪一段

三支腳本的畫面輸出照原樣流出來，不攔不改 —— 哪一步出事、訊息長什麼樣，和單獨
跑那一支完全一樣。這一支只在每一步前面加一行標題，最後把三個檔案的位置列出來。

**為什麼是三個獨立的行程，不是 import 進來呼叫**：那三支各自有自己的設定區、
自己的 argparse、自己的全域狀態（規則、案例表），而且 analyze_log.py 在同一個
行程裡只載一次規則。串成一個行程要嘛複製它們的 main()、要嘛去動它們的全域變數，
兩種都會讓「單獨跑那一支」和「串起來跑」慢慢長出差異 —— 而那種差異只會在出事
的時候才被發現。開三個行程換到的是：這一支永遠不可能和它們不一致。

回傳值
------
    0   三步都過了
    1   某一步失敗（失敗的那一步自己已經把原因印出來了）
    2   命令列參數就不對（log 找不到、--out-dir 建不出來）

哪一步的哪個回傳值算過，寫在設定區的 STEPS 裡。收集腳本回 1 是「有格式問題但
JSON 照產」—— 那個照跑，只是把警告再喊一次；回 2 是「什麼都沒產」，那就停。
"""

import argparse
import os
import subprocess
import sys
import unicodedata


# ===========================================================================
# 設定區
# ===========================================================================

# 三支腳本的檔名。和這一支放在同一個資料夾。
COLLECT_SCRIPT = "collect_rules_from_confluence.py"
ANALYZE_SCRIPT = "analyze_log.py"
FORMAT_SCRIPT = "format_report_note.py"

# 第一步固定帶的參數。預設是 --all（從 ROOT_PAGE 一路往下收完），要改成只收
# 某幾支就把它換成 ["v1.0, ssd, feat, p1"] 這種路徑字串。
COLLECT_ARGS = ["--all"]

# 三個產出的檔名。預設和那三支腳本設定區裡的預設同名，所以之後想單獨再跑一次
# 其中一支，不給參數也讀得到同一份。
RULES_NAME = "rules.json"
REPORT_NAME = "report.json"
NOTE_NAME = "note.txt"

# 產出寫到哪個資料夾。空字串＝這個檔案所在的資料夾（tools/），也就是那三支
# 腳本的預設位置。命令列的 --out-dir 優先。
OUT_DIR = ""

# 哪一步的哪些回傳值算過。第二個值是「算過但要再喊一次警告」的那些。
#   (標題, 腳本, 算過的回傳值, 要再喊一次警告的回傳值)
STEPS = (
    ("收規則", COLLECT_SCRIPT, (0, 1), (1,)),
    ("分析 log", ANALYZE_SCRIPT, (0,), ()),
    ("組貼上用的文字", FORMAT_SCRIPT, (0,), ()),
)

# 每一步前面那一行標題的樣子。{index}／{total}／{title}
STEP_BANNER = "=== {index}/{total} {title} ==="

# 跑完最後那一段。
DONE_LEAD = "三步都過了，產出："
DONE_LINE = "  {label}: {path}"

# 標籤對齊到幾個半形字寬。中文字算兩個寬 —— 用 %-8s 補的話，中文標籤會短一半。
LABEL_WIDTH = 7

# 用哪一個 python 跑那三支。空字串＝跑這一支的那一個（sys.executable），
# 所以虛擬環境、python3 的位置都不用再操心。
PYTHON = ""

# ===========================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))


def _pad(label):
    """把標籤補到 LABEL_WIDTH 個半形字寬。

    "產出" 是兩個全形字（四個字寬），"log" 是三個半形字（三個字寬）——
    照字數補的話兩行的冒號對不齊，而那三支腳本的診斷行全部是對齊的。
    """
    width = sum(2 if unicodedata.east_asian_width(one) in "WF" else 1
                for one in label)
    return label + " " * max(1, LABEL_WIDTH - width)


def _python():
    return PYTHON or sys.executable


def _script(name):
    return os.path.join(_HERE, name)


def _clear(path):
    """跑某一步之前先把它的產出刪掉。

    不刪的話，那一步失敗時留在原地的是**上一次**的檔案，而時間戳和內容都看不
    出來它是舊的 —— 接下來不管是人還是下一步，讀到的都是對不上這次 log 的東西。
    """
    if not os.path.isfile(path):
        return
    try:
        os.remove(path)
    except (IOError, OSError) as exc:
        print("⚠️ 刪不掉上一次的 %s（%s）—— 這一步要是失敗，留在那裡的會是舊檔"
              % (path, getattr(exc, "strerror", exc)), file=sys.stderr)


def run_step(index, total, title, argv, ok_codes, warn_codes):
    """跑一步。回 True 表示可以往下走。

    子行程的 stdout／stderr 直接繼承，不收進來再印 —— 收進來就得決定什麼時候
    印、要不要分流，而那三支是「診斷走 stderr、產出走 stdout」的，攔一手就會
    把那個分法弄壞（例如 analyze_log.py --dry-run 的 prompt 走 stdout）。
    """
    print("")
    print(STEP_BANNER.format(index=index, total=total, title=title))
    # 標題要在子行程的輸出之前出現。繼承的檔案描述器各自有自己的緩衝區，
    # 不先 flush 的話這一行會跑到後面去。
    sys.stdout.flush()
    sys.stderr.flush()

    try:
        code = subprocess.call([_python()] + argv)
    except (IOError, OSError) as exc:
        print("跑不起來 %s（%s）" % (argv[0], getattr(exc, "strerror", exc)),
              file=sys.stderr)
        return False

    if code in warn_codes:
        print("⚠️ 這一步回 %d —— 上面那些問題照原樣留著，但產出有了，繼續往下。"
              % code, file=sys.stderr)

    if code in ok_codes:
        return True

    print("", file=sys.stderr)
    print("第 %d 步（%s）失敗，回傳值 %d —— 停在這裡，後面兩步不跑。"
          % (index, title, code), file=sys.stderr)
    return False


def _produced(path, what):
    """那一步說它成功了，確認檔案真的在。

    這一關擋的是「回 0 但沒寫出檔案」：那三支寫檔失敗時有幾條路是印一行警告、
    照樣回 0（報告已經印在畫面上了，對它們來說不算失敗）。沒有這一關的話，
    下一步會去讀一個不存在的檔，而錯誤訊息會變成「找不到 report.json」，
    離成因兩步遠。
    """
    if os.path.isfile(path):
        return True
    print("", file=sys.stderr)
    print("那一步回 0，但是 %s 沒有出現在 %s —— 上面應該有一行寫檔的警告。"
          % (what, path), file=sys.stderr)
    return False


def main():
    try:
        # line_buffering：這一支的訊息有些走 stdout、有些走 stderr，而 stdout
        # 被接到管線或檔案時是整塊緩衝的 —— 不開的話 `run_all.py … > out.txt`
        # 裡面的順序會亂掉（stderr 的錯誤跑到 stdout 的標題前面）。
        sys.stdout.reconfigure(encoding="utf-8", errors="replace",
                               line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, TypeError):
        pass

    parser = argparse.ArgumentParser(
        description="一個 log，三步跑完：收規則 → 分析 → 組成貼上用的文字",
        epilog="例：%(prog)s mylog.log --out-dir ./out")
    parser.add_argument("log", metavar="log 路徑",
                        help="要分析的 log 檔")
    parser.add_argument("--out-dir", metavar="資料夾",
                        help="三個產出寫到這裡；不給就用設定區的 OUT_DIR"
                             "（預設是這個檔案所在的資料夾）")
    parser.add_argument("--demo", action="store_true",
                        help="第一步用收集腳本的內建假頁面，不連線、"
                             "不需要 requests")
    parser.add_argument("--skip-collect", action="store_true",
                        help="不收規則，直接用產出資料夾裡現成的 %s"
                             % RULES_NAME)
    parser.add_argument("--phase", metavar="段落",
                        choices=("pre", "main", "post"),
                        help="指定分析哪一段（pre／main／post）；"
                             "不給就讓 analyze_log.py 自己挑")
    args = parser.parse_args()

    log_path = os.path.abspath(args.log)
    if not os.path.isfile(log_path):
        print("找不到 log：%s" % log_path, file=sys.stderr)
        if os.path.isdir(log_path):
            print("（那是一個目錄，不是檔案）", file=sys.stderr)
        return 2

    out_dir = args.out_dir or OUT_DIR or _HERE
    out_dir = os.path.abspath(out_dir)
    if not os.path.isdir(out_dir):
        try:
            os.makedirs(out_dir)
        except (IOError, OSError) as exc:
            print("建不出 --out-dir %s（%s）"
                  % (out_dir, getattr(exc, "strerror", exc)), file=sys.stderr)
            return 2

    rules_path = os.path.join(out_dir, RULES_NAME)
    report_path = os.path.join(out_dir, REPORT_NAME)
    note_path = os.path.join(out_dir, NOTE_NAME)

    # 路徑都換成絕對路徑再交出去。那三支的相對路徑規則不一樣（命令列的 -o 相對
    # 於工作目錄，--rules 相對於 tools/），絕對路徑在三支底下都是同一個意思。
    print("%s: %s" % (_pad("log"), log_path))
    print("%s: %s" % (_pad("產出"), out_dir))

    total = len(STEPS)

    # ---- 1. 收規則 -------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[0]
    if args.skip_collect:
        print("")
        print(STEP_BANNER.format(index=1, total=total, title=title))
        print("--skip-collect：不收規則，用現成的 %s" % rules_path)
        if not os.path.isfile(rules_path):
            print("", file=sys.stderr)
            print("但是那個檔案不在。先不帶 --skip-collect 跑一次，"
                  "或用 --out-dir 指到已經有 %s 的資料夾。" % RULES_NAME,
                  file=sys.stderr)
            return 2
    else:
        argv = [_script(script)] + list(COLLECT_ARGS) + ["-o", rules_path]
        if args.demo:
            argv.append("--demo")
        _clear(rules_path)
        if not run_step(1, total, title, argv, ok_codes, warn_codes):
            return 1
        if not _produced(rules_path, "規則 JSON"):
            return 1

    # ---- 2. 分析 ---------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[1]
    argv = [_script(script), log_path, "--rules", rules_path, "-o", report_path]
    if args.phase:
        argv += ["--phase", args.phase]
    _clear(report_path)
    if not run_step(2, total, title, argv, ok_codes, warn_codes):
        return 1
    if not _produced(report_path, "報告 JSON"):
        return 1

    # ---- 3. 組文字 -------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[2]
    argv = [_script(script), report_path, "-o", note_path]
    _clear(note_path)
    if not run_step(3, total, title, argv, ok_codes, warn_codes):
        return 1
    if not _produced(note_path, "貼上用的文字"):
        return 1

    print("")
    print(DONE_LEAD)
    for label, path in (("規則", rules_path),
                        ("報告", report_path),
                        ("貼上用", note_path)):
        print(DONE_LINE.format(label=_pad(label), path=path))

    return 0


if __name__ == "__main__":
    sys.exit(main())
