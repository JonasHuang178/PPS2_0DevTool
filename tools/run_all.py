#!/usr/bin/env python3
"""一個 log，四步跑完：讀 log → 收規則 → 分析 → 組成貼上用的文字。

    1. pps_log_utils.parse_file(log)            →  log.json
       （切好段、帶每一段的原文；解析結果同時決定下一步要走哪一條路徑）
    2. collect_rules_from_confluence.py <路徑>  →  rules.json
    3. analyze_log.py --log-json log.json
                      --rules rules.json        →  report.json
    4. format_report_note.py report.json        →  note.txt

第一步在這個行程裡做 —— 它只是呼叫共用模組，沒有設定區也沒有全域狀態。後面
三步各開一個行程。

log 只解析一次：第一步的那一份 JSON 既拿來組路徑，也直接交給第三步（`--log-json`），
所以「決定去收哪些規則」和「送進 AI 的內容」看到的是同一份切段結果。

四層路徑是怎麼來的
------------------
    第一層   固定不變，設定區最上面的 PATH_LEVEL_1 —— 產品那一頁
    第二層   log 裡的 APP Release Version
    第三層   Category
    第四層   Pattern Name

所以同一支工具對不同的 log 會去收不同的規則 —— 規則跟著測項走，不跟著工具走。
第二層在 log 裡找不到時退到 PATH_LEVEL_2_WHEN_MISSING（預設 "develop"）；第三、
四層沒有退路，缺了就停（為什麼，見 derive_path 的說明）。

用法：

    python tools/run_all.py mylog.log
    python tools/run_all.py mylog.log --out-dir ./out
    python tools/run_all.py mylog.log --demo          # 不連線，用內建的假頁面
    python tools/run_all.py mylog.log --skip-collect  # 用現成的 rules.json
    python tools/run_all.py mylog.log --phase pre     # 指定判哪一段
    python tools/run_all.py mylog.log --path "v1.0, ssd, feat, p1"
                                                      # 不照 log 組，用這一條

那三支腳本的畫面輸出照原樣流出來，不攔不改 —— 哪一步出事、訊息長什麼樣，和單獨
跑那一支完全一樣。這一支只在每一步前面加一行標題，最後把產出的位置列出來。

**為什麼是三個獨立的行程，不是 import 進來呼叫**：那三支各自有自己的設定區、
自己的 argparse、自己的全域狀態（規則、案例表），而且 analyze_log.py 在同一個
行程裡只載一次規則。串成一個行程要嘛複製它們的 main()、要嘛去動它們的全域變數，
兩種都會讓「單獨跑那一支」和「串起來跑」慢慢長出差異 —— 而那種差異只會在出事
的時候才被發現。開三個行程換到的是：這一支永遠不可能和它們不一致。

回傳值
------
    0   三步都過了
    1   某一步失敗（失敗的那一步自己已經把原因印出來了）
    2   還沒開始就不成立：log 找不到或讀不了、--out-dir 建不出來、
        log 裡沒有 Category／Pattern Name（組不出路徑）

哪一步的哪個回傳值算過，寫在設定區的 STEPS 裡。收集腳本回 1 是「有格式問題但
JSON 照產」—— 那個照跑，只是把警告再喊一次；回 2 是「什麼都沒產」，那就停。
"""

import argparse
import json
import os
import subprocess
import sys
import unicodedata

# 讓 `from script_utils import pps_log_utils` 找得到。打包成單一檔的時候，
# 這一行指到的路徑不存在也無妨 —— 那時路徑已經由單一檔自己掛好了。
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from script_utils import logger            # noqa: E402  （掛好路徑才 import）
from script_utils import pps_log_utils     # noqa: E402


# ===========================================================================
# 設定區
# ===========================================================================

# ---------------------------------------------------------------------------
# 去 Confluence 收規則時走的那四層路徑
# ---------------------------------------------------------------------------

# 【第一層，固定不變】產品那一頁的名稱。要改就改這一行。
#
# 先寫死一個產品。要改成跟著 log 走的話，log 裡有 ModelNumber（SSD-E27T-1TB）
# 和 Category（E27T）可以用 —— 把它加進下面的 PATH_FIELDS、層號填 1 就好。
PATH_LEVEL_1 = "valition"

# 第二層是 log 裡的 APP Release Version。log 裡沒有那一行（或那一行是空的）時
# 用這個字串 —— 還沒出版的 pattern 就是跑在那條分支上。
PATH_LEVEL_2_WHEN_MISSING = "develop"

# 第二、三、四層各取 pps_log_utils 解析結果 info 底下的哪一個欄位。
#   (群組, 欄位)，順序就是第二、三、四層 —— 第一層是上面那個固定字串。
#
# 這張表寫成設定而不是寫死：哪一個欄位對應頁面階層的哪一層，是 Confluence 上
# 那棵樹怎麼長的問題，不是解析 log 的問題。樹改了只要動這三行。
PATH_FIELDS = (
    ("pattern", "tool_version"),   # 第二層：APP Release Version
    ("pattern", "category"),       # 第三層：Category（E27T 這種）
    ("pattern", "name"),           # 第四層：Pattern Name（PPS2_E27T_RDT 這種）
)

# 畫面上印這三層時用的標籤，順序和 PATH_FIELDS 相同。
PATH_FIELD_LABELS = ("APP Release Version", "Category", "Pattern Name")

# 上面那三個欄位各是第幾層。沒列到的那一層（第一層）就是固定字串 PATH_LEVEL_1。
PATH_FIELD_LEVELS = (2, 3, 4)

# 四層之間用什麼隔開。要和收集腳本設定區的 PATH_SEPARATOR 一致 —— 那一支拿到
# 的是一個字串，由它自己切開。
PATH_SEPARATOR = ","

# ---------------------------------------------------------------------------

# 三支腳本的檔名。和這一支放在同一個資料夾。
COLLECT_SCRIPT = "collect_rules_from_confluence.py"
ANALYZE_SCRIPT = "analyze_log.py"
FORMAT_SCRIPT = "format_report_note.py"

# 收規則那一步除了路徑以外還要帶的參數。平常空的；要改成不挑路徑、整棵收完，
# 就填 ["--all"]（那時路徑不會送出去）。
COLLECT_ARGS = []

# 四個產出的檔名。後三個和那三支腳本設定區裡的預設同名，所以之後想單獨再跑一
# 次其中一支，不給參數也讀得到同一份。
LOG_NAME = "log.json"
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

# 第一步（在這個行程裡做的那一步）的標題。
PARSE_TITLE = "讀 log"

# 跑完最後那一段。
DONE_LEAD = "四步都過了，產出："
DONE_LINE = "  {label}: {path}"

# 標籤對齊到幾個半形字寬。中文字算兩個寬 —— 用 %-8s 補的話，中文標籤會短一半。
# 最長的是 "log JSON"（八個半形字寬）。
LABEL_WIDTH = 9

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
        logger.warn("刪不掉上一次的 %s（%s）—— 這一步要是失敗，留在那裡的會是舊檔"
                    % (path, getattr(exc, "strerror", exc)))


def _field(doc, group, field):
    """解析結果裡的某一個欄位，一律回字串。

    pps_log_utils 保證回來的是**完整**的結構（缺的欄位是空字串，不是鍵不
    存在），所以這裡的 get 只是防著「哪天多了一個群組」而已。
    """
    return ((doc.get("info") or {}).get(group) or {}).get(field) or ""


def derive_path(doc):
    """照解析結果組出四層路徑，回 (四層, 第二層是不是退回預設值, 缺哪幾層)。

    第二層（APP Release Version）找不到時退到 PATH_LEVEL_2_WHEN_MISSING ——
    還沒出版的 pattern 跑在那條分支上，那是正常狀況，不是錯誤。

    第三、四層**沒有退路**：category 和 pattern 名稱是「這份 log 是哪一個測項」
    的唯一依據。隨便挑一個或退到某個預設值，等於去收別人的規則 —— 而收到的
    規則看起來完全正常，分析也會照跑，最後給出一份有自信但張冠李戴的報告。
    停在這裡、說哪一層缺了，比那個便宜得多。
    """
    values = []
    fallback = False
    missing = []

    for index, (group, field) in enumerate(PATH_FIELDS):
        value = _field(doc, group, field).strip()
        if not value:
            if PATH_FIELD_LEVELS[index] == 2:
                value = PATH_LEVEL_2_WHEN_MISSING
                fallback = True
            else:
                missing.append("第 %d 層 %s（info[%r][%r]）"
                               % (PATH_FIELD_LEVELS[index],
                                  PATH_FIELD_LABELS[index], group, field))
        values.append(value)

    # 四層照這一行組起來：固定的那一層，加上 log 讀到的三個值。要再換層就改這裡。
    levels = [PATH_LEVEL_1, values[0], values[1], values[2]]

    return levels, fallback, missing


def _sections_line(doc):
    """切段那一行：五段都在，還是斷在哪一段。"""
    if doc.get("truncated_at"):
        return "斷在 %s" % doc["truncated_at"]
    skipped = doc.get("skipped_sections") or []
    if skipped:
        return "少了 %s" % "、".join(skipped)
    return "五段完整"


def write_log_json(doc, path):
    """把解析結果寫成 JSON，給第三步的 --log-json 吃。

    寫不出來就停，不像那三支那樣「印個警告照樣往下」—— 下一步的輸入就是這個
    檔案，沒有它第三步只能回頭自己再讀一次 log，那就變成同一份 log 解析兩次，
    而兩次之間沒有任何東西保證結果一樣。
    """
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(doc, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (IOError, OSError, ValueError) as exc:
        logger.error("寫不出 %s（%s）" % (path, getattr(exc, "strerror", exc)))
        return False
    return True


def retry_with_develop(levels, fallback, pinned):
    """第二層走不到的時候，要不要改用 PATH_LEVEL_2_WHEN_MISSING 再走一次。

    回換好的四層，或 None（不重試）。

    為什麼重試：第二層是版本頁，而「那一版的頁面還沒建」是常態 —— 新的 release
    出來、規則還沒搬過去的那段時間，規則就只在 develop 那一邊。那時候停下來等於
    「有規則可用卻不用」。重試之後路徑會印出來，也會記一筆警告，所以不會變成
    「安靜地換了一條路」。

    三種情況不重試：路徑是 --path 指定的（人指的就照人指的走）、第二層本來就
    已經是那個退路（再試一次是同一條路徑）、或者退路是空字串（設定關掉了）。
    """
    if pinned or fallback or not PATH_LEVEL_2_WHEN_MISSING:
        return None
    if levels[1] == PATH_LEVEL_2_WHEN_MISSING:
        return None
    changed = list(levels)
    changed[1] = PATH_LEVEL_2_WHEN_MISSING
    return changed


def _why_path_failed(levels, fallback):
    """收規則那一步失敗之後，補一句「這條路徑是怎麼來的」。

    收集腳本自己已經把「哪一層走不下去、那一層有哪些頁面」印出來了，這裡不重複
    它 —— 只補它不可能知道的那一件事：這四層不是誰手打的，是從這份 log 讀出來
    的，所以「頁面不存在」的意思是 Confluence 上還沒有這個測項的那一頁。
    """
    logger.error("那一條路徑是照這份 log 組出來的：%s" % " / ".join(levels))
    if fallback:
        logger.error("第二層是 %r —— 這份 log 裡沒有 APP Release Version，照設定退到"
                     "這個值。" % levels[1])
    else:
        logger.error("第二層 %r 是 log 裡的 APP Release Version。Confluence 上走不到"
                     "的話，就是那一頁還沒建。" % levels[1])
    logger.error("要先驗規則、不想被路徑卡住，可以用 --path 指一條現成的，"
                 "或把設定區的 COLLECT_ARGS 改成 [\"--all\"]。")


def run_step(index, total, title, argv, ok_codes, warn_codes, fatal=True):
    """跑一步。回 True 表示可以往下走。

    子行程的 stdout／stderr 直接繼承，不收進來再印 —— 收進來就得決定什麼時候
    印、要不要分流，而那三支是「診斷走 stderr、產出走 stdout」的，攔一手就會
    把那個分法弄壞（例如 analyze_log.py --dry-run 的 prompt 走 stdout）。
    """
    logger.info(STEP_BANNER.format(index=index, total=total, title=title))
    # 標題要在子行程的輸出之前出現。logging 每寫一筆就 flush，所以 stderr
    # 這一邊不必管；stdout 這一邊這支已經不印東西了，但子行程會印（產出），
    # 而繼承來的那個描述器有自己的緩衝區 —— 保險起見照樣清一次。
    sys.stdout.flush()

    try:
        code = subprocess.call([_python()] + argv)
    except (IOError, OSError) as exc:
        logger.error("跑不起來 %s（%s）" % (argv[0], getattr(exc, "strerror", exc)))
        return False

    if code in warn_codes:
        logger.warn("這一步回 %d —— 上面那些問題照原樣留著，但產出有了，繼續往下。"
                    % code)

    if code in ok_codes:
        return True

    # fatal=False：呼叫端還有一條路可以試（第二層的退路），所以不要說「停在
    # 這裡」—— 那一行會變成假的，而看 log 的人會以為整支停了。
    logger.error("第 %d 步（%s）失敗，回傳值 %d —— %s"
                 % (index, title, code,
                    "停在這裡，後面的步驟不跑。" if fatal
                    else "還有一條路可以試。"))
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
    logger.error("那一步回 0，但是 %s 沒有出現在 %s —— 上面應該有一行寫檔的警告。"
                 % (what, path))
    return False


def main():
    try:
        # 這一支自己只印診斷（走 logger，一律 stderr），stdout 從頭到尾留給
        # 子行程的產出。line_buffering 還是要開：stdout 被接到管線或檔案時是
        # 整塊緩衝的，而子行程的輸出和這一邊是兩個緩衝區 —— 不開的話
        # `run_all.py … > out.txt` 裡面的順序會亂掉。
        sys.stdout.reconfigure(encoding="utf-8", errors="replace",
                               line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, TypeError):
        pass

    parser = argparse.ArgumentParser(
        description="一個 log，四步跑完：讀 log → 收規則 → 分析 → "
                    "組成貼上用的文字",
        epilog="例：%(prog)s mylog.log --out-dir ./out")
    parser.add_argument("log", metavar="log 路徑",
                        help="要分析的 log 檔")
    parser.add_argument("--out-dir", metavar="資料夾",
                        help="四個產出寫到這裡；不給就用設定區的 OUT_DIR"
                             "（預設是這個檔案所在的資料夾）")
    parser.add_argument("--demo", action="store_true",
                        help="收規則那一步用收集腳本的內建假頁面，不連線、"
                             "不需要 requests")
    parser.add_argument("--skip-collect", action="store_true",
                        help="不收規則，直接用產出資料夾裡現成的 %s"
                             % RULES_NAME)
    parser.add_argument("--phase", metavar="段落",
                        choices=("pre", "main", "post"),
                        help="指定分析哪一段（pre／main／post）；"
                             "不給就讓 analyze_log.py 自己挑")
    parser.add_argument("--path", metavar="四層路徑",
                        help="不照 log 的解析結果組路徑，直接用這一條，"
                             '逗號分隔，例如 "v1.0, ssd, feat, p1"')
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 等級的診斷訊息也印出來（一律走 stderr）")
    args = parser.parse_args()
    logger.set_verbose(args.verbose)

    # -v 要往下傳：那三支各自有自己的 logger 設定（同一個模組，不同的行程）。
    step_flags = ["-v"] if args.verbose else []

    log_path = os.path.abspath(args.log)
    if not os.path.isfile(log_path):
        logger.error("找不到 log：%s" % log_path)
        if os.path.isdir(log_path):
            logger.error("（那是一個目錄，不是檔案）")
        return 2

    out_dir = args.out_dir or OUT_DIR or _HERE
    out_dir = os.path.abspath(out_dir)
    if not os.path.isdir(out_dir):
        try:
            os.makedirs(out_dir)
        except (IOError, OSError) as exc:
            logger.error("建不出 --out-dir %s（%s）"
                         % (out_dir, getattr(exc, "strerror", exc)))
            return 2

    log_json_path = os.path.join(out_dir, LOG_NAME)
    rules_path = os.path.join(out_dir, RULES_NAME)
    report_path = os.path.join(out_dir, REPORT_NAME)
    note_path = os.path.join(out_dir, NOTE_NAME)

    # 路徑都換成絕對路徑再交出去。那三支的相對路徑規則不一樣（命令列的 -o 相對
    # 於工作目錄，--rules 相對於 tools/），絕對路徑在三支底下都是同一個意思。
    logger.info("%s: %s" % (_pad("log"), log_path))
    logger.info("%s: %s" % (_pad("產出"), out_dir))

    total = 1 + len(STEPS)

    # ---- 1. 讀 log -------------------------------------------------------
    logger.info(STEP_BANNER.format(index=1, total=total, title=PARSE_TITLE))
    _clear(log_json_path)
    try:
        doc = pps_log_utils.parse_file(log_path, include_lines=True)
    except pps_log_utils.PpsLogError as exc:
        logger.error("讀不了這份 log：%s" % exc)
        return 2

    logger.info("%s: %d 行，%s，找到 %d 個欄位"
                % (_pad("解析"), doc["source"]["line_count"],
                   _sections_line(doc), doc["found"]))

    levels, fallback, missing = derive_path(doc)
    width = max(len(one) for one in PATH_FIELD_LABELS)
    for index, label in enumerate(PATH_FIELD_LABELS):
        group, field = PATH_FIELDS[index]
        value = _field(doc, group, field).strip()
        logger.info("  第 %d 層 %-*s : %s"
                    % (PATH_FIELD_LEVELS[index], width, label,
                       value or "（log 裡沒有）"))

    if fallback:
        logger.info("  ↑ 第二層沒有，照設定用 %r" % PATH_LEVEL_2_WHEN_MISSING)

    if missing and not args.path:
        logger.error("組不出路徑：%s —— 這幾層沒有退路。" % "、".join(missing))
        logger.error("這份 log 的結果區塊裡應該有一行「Category, Pattern Name」。"
                     "先用 analyze_log.py <log> --facts 看看解析到了什麼。")
        return 2

    if args.path:
        levels = [one.strip() for one in args.path.split(PATH_SEPARATOR)]
        logger.info("%s: %s（--path 指定的，不是照 log 組的）"
                    % (_pad("路徑"), " / ".join(levels)))
    else:
        logger.info("%s: %s" % (_pad("路徑"), " / ".join(levels)))

    if not write_log_json(doc, log_json_path):
        return 1
    logger.info("%s: %s" % (_pad("寫出"), log_json_path))

    # ---- 2. 收規則 -------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[0]
    if args.skip_collect:
        logger.info(STEP_BANNER.format(index=2, total=total, title=title))
        logger.info("--skip-collect：不收規則，用現成的 %s" % rules_path)
        if not os.path.isfile(rules_path):
            logger.error("但是那個檔案不在。先不帶 --skip-collect 跑一次，"
                         "或用 --out-dir 指到已經有 %s 的資料夾。" % RULES_NAME)
            return 2
    else:
        def collect_argv(four):
            """收規則那一步的命令列。重試時只有四層會換，其餘一模一樣。"""
            argv = [_script(script)] + step_flags + list(COLLECT_ARGS)
            if "--all" not in COLLECT_ARGS:
                argv.append(("%s " % PATH_SEPARATOR).join(four))
            argv += ["-o", rules_path]
            if args.demo:
                argv.append("--demo")
            return argv

        _clear(rules_path)
        retry = retry_with_develop(levels, fallback, bool(args.path))
        if not run_step(2, total, title, collect_argv(levels),
                        ok_codes, warn_codes, fatal=retry is None):
            # 第二層那一頁不在的時候再用退路走一次（見 retry_with_develop）。
            # 走不到的是第一層的話這一次也會失敗，而收集腳本兩次都會指名是
            # 第一層 —— 多一次請求，換掉「那一版還沒建頁面就整個停掉」。
            again = retry
            if again is None:
                _why_path_failed(levels, fallback)
                return 1
            logger.warn("那條路徑走不到。第二層 %r 是 log 裡的 APP Release "
                        "Version —— 改用 %r 再走一次。"
                        % (levels[1], PATH_LEVEL_2_WHEN_MISSING))
            levels = again
            fallback = True
            logger.info("%s: %s（第二層退到設定的預設值）"
                        % (_pad("路徑"), " / ".join(levels)))
            _clear(rules_path)
            if not run_step(2, total, title, collect_argv(levels),
                            ok_codes, warn_codes):
                _why_path_failed(levels, fallback)
                return 1
        if not _produced(rules_path, "規則 JSON"):
            return 1

    # ---- 3. 分析 ---------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[1]
    argv = [_script(script), "--log-json", log_json_path,
            "--rules", rules_path, "-o", report_path] + step_flags
    if args.phase:
        argv += ["--phase", args.phase]
    _clear(report_path)
    if not run_step(3, total, title, argv, ok_codes, warn_codes):
        return 1
    if not _produced(report_path, "報告 JSON"):
        return 1

    # ---- 4. 組文字 -------------------------------------------------------
    title, script, ok_codes, warn_codes = STEPS[2]
    argv = [_script(script), report_path, "-o", note_path] + step_flags
    _clear(note_path)
    if not run_step(4, total, title, argv, ok_codes, warn_codes):
        return 1
    if not _produced(note_path, "貼上用的文字"):
        return 1

    logger.info(DONE_LEAD)
    for label, path in (("log JSON", log_json_path),
                        ("規則", rules_path),
                        ("報告", report_path),
                        ("貼上用", note_path)):
        logger.info(DONE_LINE.format(label=_pad(label), path=path))

    return 0


if __name__ == "__main__":
    sys.exit(main())
