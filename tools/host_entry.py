#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""那個系統上的入口：沒有命令列、logger 失效、結果走 fa.emit()。

它只會跑 `python add_analysis_note.py`，一個參數都不給。所以要分析哪一份 log 不能從
argv 來，得問它；訊息不能走 stderr（logger 在那邊失效），得交給它的
fa.log()；結果不能走 stdout，得交給它的 fa.emit()。

這一支只做那三件轉接，流程本身（run_all 的四步）一行都不用改：

    1. fa_helper 匯入得到，就是「在那個系統上」      → host 模式
    2. 把 script_utils.logger 換成轉去 fa.log() 的同名模組
    3. 組出 run_all 要的 sys.argv（log 路徑 + --out-dir）
    4. 跑完把 04_note.txt 讀起來交給 fa.emit()

本機跑（`python add_analysis_note.py mylog.log`）匯入不到 fa_helper，這一支就什麼都
不做，照原本的命令列流程走 —— 同一個檔案兩種環境，不必各維護一份，也不必在
那個系統上才能測前面三步。

那個系統的介面寫在下面的「對接區」。手上沒有它的文件，所以每一個假設都放成
一行，錯了就改那一行、重新打包：

    fa_helper.payload()      這一次的任務資料
    fa_helper.issue_key(p)   單號
    fa_helper.log_file()     要分析的 log 的**路徑**
    fa_helper.log(訊息)      一個字串，只有一種等級
    fa_helper.emit(文字)     結果
"""

import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import types


# ===========================================================================
# 對接區
# ===========================================================================

# 匯入得到這個名字就算「在那個系統上」。匯入不到就是本機，照命令列走。
HOST_MODULE = "fa_helper"

# 四個產物（01_log.json、02_rules.json、03_report.json、04_note.txt）寫到哪。
# 空字串＝每一次跑都開一個臨時資料夾。
#
# 名字和 run_all 的 OUT_DIR 刻意不同：單一檔最上面那個設定區一個名字只能
# 搬到一支去。刻意不用 run_all 的預設（腳本自己旁邊）：那個系統上的腳本資料夾可能是唯讀
# 的，而且同一支可能同時跑好幾個單號 —— 共用一個資料夾的話，每一步都會先刪掉
# 舊檔再寫，兩個單號互相蓋掉對方的 02_rules.json，而且沒有人會喊。
HOST_OUT_DIR = ""

# 跑完要不要把那個臨時資料夾刪掉。
#   False  留著，並且把路徑 log 出來（預設）—— 出事的時候那四個檔案是唯一
#          的線索，而「成功了才刪」會剛好在最需要它們的時候刪掉
#   True   刪掉
CLEAN_UP = False

# 要不要打開 DEBUG（等於命令列的 -v）。**這一個只管送給那個系統的那一路** ——
# 寫進 run.log 的那一路由 HOST_FILE_VERBOSE 決定，兩者分開。
#
# 分開是刻意的：那個系統只有一種等級，DEBUG 全送會把它的畫面淹掉，所以這一個
# 實務上永遠是 False；但 debug 要的細節（prompt 全文、AI 的原始回覆）正是
# DEBUG 等級的東西。分開之後畫面乾淨、檔案齊全。
HOST_VERBOSE = False


# --- 落地的那一份 log ------------------------------------------------------
#
# 那個系統的 fa_helper.log() 把訊息送到哪裡去、留多久，是它的事，而且所有單號
# 的訊息混在一起。所以自己也留一份：一次執行一個資料夾，裡面有那一次的訊息全文
# 和四個產物。
#
# 版面是三層 —— <HOST_LOG_DIR>/<日期>/<時間>-<單號>/
#
#     /var/log/add_analysis_note/20261219/104233-FA-1234/run.log
#                                              /01_log.json
#                                              /02_rules.json
#                                              /03_report.json
#                                              /04_note.txt
#
# 日期自己一層的好處：runs.jsonl 跟著那一天走，而且要清掉舊的 log 時刪一整天
# 只要刪一個資料夾（這支自己不刪，見檔尾）。

# run.log、runs.jsonl 和四個產物放哪。
#   ""（預設）  跟著 HOST_OUT_DIR 走；HOST_OUT_DIR 也空的話用臨時資料夾
#   路徑        就放這裡，底下再分日期與那一次
#
# 填一個固定路徑是建議做法 —— 臨時資料夾會被系統清掉，而「出事之後才想去看」
# 的時候它多半已經不在了。
HOST_LOG_DIR = ""

# 那一次的訊息全文寫成什麼檔名。空字串＝不寫（只送給那個系統）。
RUN_LOG_NAME = "run.log"

# run.log 要不要連 DEBUG 一起寫。
#   True（預設）  全寫 —— prompt 全文、AI 的原始回覆都在 DEBUG 等級，而那兩樣
#                 正是出事時唯一看得出成因的東西
#   False         只寫 INFO 以上，和送給那個系統的那一路一樣
HOST_FILE_VERBOSE = True

# 一行一次執行的索引檔，寫在日期那一層。空字串＝不寫。
#
# 一行是一個 JSON 物件，所以查「昨天哪幾次失敗」「哪些是 AI 逾時」都是一道
# grep 或 jq。跨天就 cat 起來：
#
#     cat /var/log/add_analysis_note/*/runs.jsonl | grep '"code": 1'
RUNS_INDEX_NAME = "runs.jsonl"

# run id 與資料夾名怎麼組。{date}／{time}／{issue} 會被換掉。
#   RUN_ID     訊息前綴用的，要能在那個系統的畫面上一眼認出是哪一次
#   RUN_LEAF   第二層資料夾的名字（第一層固定是 {date}）
RUN_ID_FORMAT = "{date}-{time}-{issue}"
RUN_LEAF_FORMAT = "{time}-{issue}"

# 拿不到單號時，名字裡那一段用什麼字。
RUN_NO_ISSUE = "no-issue"

# 同名資料夾最多往後找幾個（-2、-3…）。同一個單號在同一秒跑兩次才會用到。
DIR_COLLISION_LIMIT = 50

# 每一行訊息前面要不要帶 run id。
#
# 帶著它，那個系統的畫面上混了幾十個單號也撈得出同一次執行 —— 而且那個字串就是
# 磁碟上資料夾的名字，看到訊息就知道去哪裡找檔案。那是兩邊唯一的橋。
LOG_RUN_ID = True

# 每一行 log 的前綴。那個系統只有一種等級，不帶等級名的話 DEBUG 和 ERROR
# 在它的畫面上長得一模一樣。
LEVEL_MARKS = {
    "debug": "[DEBUG] ",
    "info": "[INFO ] ",
    "warn": "[WARN ] ",
    "error": "[ERROR] ",
}

# 失敗的時候要不要 emit 一段錯誤文字。
#   True   emit（預設）。內容是 FAIL_TEMPLATE，帶這一次真正的 ERROR 那幾行
#   False  不 emit，只回非 0
HOST_EMIT_ON_FAIL = True

# 失敗時 emit 的文字。%(code)s＝回傳值，%(errors)s＝這一次的 ERROR 那幾行。
#
# 不是一句固定的「分析失敗」：那個系統上看到結果的人多半看不到 log，而「收不到
# 規則」和「AI 逾時」要做的事完全不一樣。原因直接寫在結果裡，那個人才有東西可
# 以往下查。
FAIL_TEMPLATE = "分析失敗（回傳 %(code)s）\n%(errors)s"

# 一行 ERROR 都沒有留下的時候，%(errors)s 用這句。
FAIL_NO_ERRORS = "沒有留下錯誤訊息，詳情見 log。"

# 最多放幾行 ERROR（取最後幾行 —— 最後一行通常最接近真正的死因）。
FAIL_ERROR_LIMIT = 5

# 要不要把單號 log 出來。它目前**只被 log**，沒有進分析 —— 流程裡還沒有需要
# 單號的地方（貼到哪一張單是那個系統的事）。要用它就從 run() 裡那個變數接。
LOG_ISSUE_KEY = True


# ===========================================================================

_fa = None          # fa_helper 本身。host 模式才有值。
_errors = []        # 這一次跑出現過的 ERROR，失敗時要放進 emit 的文字裡。

_run_id = ""        # 這一次的名字。run() 一開始就定下來。
_run_leaf = ""      # 第二層資料夾的名字。
_run_day = ""       # 第一層資料夾的名字（日期）。
_log_handle = None  # run.log 的檔案物件。開得成才有值。
_log_pending = []   # run.log 還沒開之前的訊息，開好之後補寫進去。


def _safe_name(text, fallback):
    """把一段字變成能當檔名的樣子。

    單號是那個系統給的，形狀不保證 —— 真的出現 "/" 或空白的話，不處理就會
    寫到別的資料夾去，或是開檔直接失敗。
    """
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", (text or "").strip())
    cleaned = cleaned.strip("_.")
    return cleaned or fallback


def _write_log(line):
    """寫一行進 run.log。還沒開檔就先收著。

    log 不能把流程弄死：磁碟滿了、資料夾被收回去，都只是少一份線索，不該讓
    這一次分析失敗。所以這裡任何例外都吞掉。
    """
    if not RUN_LOG_NAME:
        return
    if _log_handle is None:
        # 開檔之前的那幾行（單號、產物路徑）也要留著 —— 出事在開檔之前的話，
        # 那幾行正是唯一的線索。
        _log_pending.append(line)
        return
    try:
        _log_handle.write(line + "\n")
        _log_handle.flush()         # 中途被砍掉時，寫到哪裡算哪裡
    except Exception:               # noqa: BLE001
        pass


def _open_run_log(folder):
    """在那一次的資料夾裡開 run.log，並把先前收著的訊息補寫進去。"""
    global _log_handle

    if not RUN_LOG_NAME or _log_handle is not None:
        return
    try:
        handle = open(os.path.join(folder, RUN_LOG_NAME), "a",
                      encoding="utf-8")
    except (IOError, OSError) as exc:
        _say("warn", "開不出 %s（%s）—— 這一次只有那個系統那一份 log",
             (RUN_LOG_NAME, getattr(exc, "strerror", exc)))
        return

    _log_handle = handle
    pending, _log_pending[:] = list(_log_pending), []
    for one in pending:
        _write_log(one)


def _close_run_log():
    global _log_handle
    if _log_handle is None:
        return
    try:
        _log_handle.close()
    except Exception:               # noqa: BLE001
        pass
    _log_handle = None


def start():
    """匯入得到 fa_helper 就是 host 模式；順手把 logger 換掉。回 True／False。

    換 logger 一定要在那四支被 exec **之前**：它們寫的是
    `from script_utils import logger`，import 當下就把那個名字綁住了，之後再
    換 sys.modules 也追不回來。所以容器的 main() 第一件事就是叫這一支。
    """
    global _fa

    try:
        _fa = __import__(HOST_MODULE)
    except ImportError:
        return False

    _install_logger()
    return True


def _say(level, msg, args=(), to_host=True):
    """一行訊息送出去，回那一行組好的文字。

    兩個去處，等級不同：
      fa.log()   那個系統的畫面。HOST_VERBOSE 關著時不送 DEBUG（shim 擋在
                 呼叫端），所有單號的訊息混在一起
      run.log    這一次自己的檔案。HOST_FILE_VERBOSE 開著就連 DEBUG 一起寫

    to_host=False 的那幾行只進檔案 —— prompt 全文、AI 的原始回覆那種，送到那
    個系統的畫面上只會把它洗掉，但它們正是出事時要看的東西。

    ERROR 順手記下來：失敗的時候 emit 的是原因，而原因就是這幾行。記在這裡而
    不是記在 shim 的 error() 裡，是因為這一支自己也會喊 ERROR（log 路徑不對、
    資料夾開不出來），那幾行一樣要進 emit。
    """
    text = msg
    if args:
        try:
            text = msg % args
        except (TypeError, ValueError):
            # 格式字串和參數對不上不該讓流程死在 log 這一行上。
            text = "%s %r" % (msg, args)
    if level == "error":
        _errors.append(text)

    mark = LEVEL_MARKS.get(level, "")
    # run id 擺在等級後面：那個系統的畫面上，等級還是第一眼看到的東西。
    tag = "[%s] " % _run_id if (LOG_RUN_ID and _run_id) else ""
    line = "%s%s%s" % (mark, tag, text)

    if to_host:
        _fa.log(line)
    if level != "debug" or HOST_FILE_VERBOSE:
        _write_log(line)
    return text


def to_file(msg, *args):
    """只寫進 run.log，不送那個系統 —— 給整段的東西用（prompt、AI 回覆）。

    那個系統的畫面一次只看得到幾十行，塞一份幾千字元的 prompt 進去等於把別的
    訊息全部洗掉。檔案沒有這個問題。
    """
    _say("debug", msg, args, to_host=False)


def _fail_text(code):
    """失敗時要 emit 的那一段。"""
    errors = _errors[-FAIL_ERROR_LIMIT:] if FAIL_ERROR_LIMIT else _errors
    return FAIL_TEMPLATE % {
        "code": code,
        "errors": "\n".join(errors) if errors else FAIL_NO_ERRORS,
    }


def _install_logger():
    """用一個同名模組頂掉 script_utils.logger。

    不是去改那四支的 import：script_utils 底下的 confluence_utils 與 ai_utils
    也會自己 log，從 sys.modules 換掉是唯一一個「每一個地方都生效」的做法。

    兩個地方都要設：sys.modules 的鍵，以及套件物件上的屬性。
    `from 套件 import 名字` 先看屬性、拿不到才去 import 子模組，只設一邊會
    變成 ImportError。
    """
    verbose = [bool(HOST_VERBOSE)]

    def debug(msg, *args):
        # **一定要走 _say**，就算不送那個系統也一樣 —— run.log 要的正是這一
        # 類訊息（prompt 全文、AI 的原始回覆）。送不送那個系統由 to_host 決
        # 定：它只有一種等級，DEBUG 全送的話畫面會被淹掉。
        _say("debug", msg, args, to_host=verbose[0])

    def info(msg, *args):
        _say("info", msg, args)

    def warn(msg, *args):
        _say("warn", msg, args)

    def error(msg, *args):
        _say("error", msg, args)

    def set_verbose(on):
        verbose[0] = bool(on)

    def is_verbose():
        return verbose[0]

    shim = types.ModuleType("script_utils.logger")
    shim.__all__ = ["debug", "info", "warn", "error", "set_verbose",
                    "is_verbose"]
    shim.debug = debug
    shim.info = info
    shim.warn = warn
    shim.error = error
    shim.set_verbose = set_verbose
    shim.is_verbose = is_verbose

    import script_utils

    sys.modules["script_utils.logger"] = shim
    script_utils.logger = shim


class _ToLog(object):
    """頂掉 sys.stdout：那個系統的結果通道是 emit()，不是 stdout。

    不直接丟掉：make_note 會把那段文字 print 出來（分開跑的時候
    stdout 就是結果通道），丟掉的話出事時連它組出什麼都看不到。
    """

    def __init__(self):
        self._buf = ""

    def write(self, text):
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                _say("info", "%s", (line,))
        return len(text)

    def flush(self):
        if self._buf.strip():
            _say("info", "%s", (self._buf,))
        self._buf = ""

    def isatty(self):
        return False


def _base_dir():
    """三層版面最上面那一層。沒設定就回空字串（改走臨時資料夾）。"""
    return HOST_LOG_DIR or HOST_OUT_DIR or ""


def _day_dir():
    """<base>/<日期>。base 沒設定時回空字串。"""
    base = _base_dir()
    return os.path.join(base, _run_day) if base else ""


def _out_dir(leaf):
    """替這一次佔一個資料夾。回 (資料夾, 是不是臨時的, 實際用的 leaf)。

    三層：<base>/<日期>/<時間>-<單號>。base 沒設定就退回臨時資料夾。

    **同名要讓路**：同一個單號在同一秒跑兩次，名字會一模一樣 —— 共用一個資料夾
    的話，第二次會先把第一次的產物刪掉再寫（run_all 每一步都先清），而且兩份
    run.log 交錯在同一個檔案裡。兩次都還在、但兩次都讀不懂。所以撞名就往後找
    -2、-3，並且把新名字回傳 —— run id 跟著它走，log 和資料夾才對得起來。

    用 os.makedirs 建而不是先 isdir 再建：兩個行程同時搶同一個名字時，先建到
    的那個贏，另一個收到 FileExistsError 就繼續往後找。先問再建會兩個都以為
    自己贏了。
    """
    base = _base_dir()

    if not base:
        try:
            return tempfile.mkdtemp(prefix="add_analysis_note-%s-" % leaf), True, leaf
        except OSError as exc:
            _say("error", "開不出臨時資料夾：%s",
                 (getattr(exc, "strerror", exc),))
            return None, False, leaf

    day_dir = os.path.join(base, _run_day)
    for attempt in range(1, DIR_COLLISION_LIMIT + 1):
        name = leaf if attempt == 1 else "%s-%d" % (leaf, attempt)
        folder = os.path.join(day_dir, name)
        try:
            os.makedirs(folder)
            return folder, False, name
        except OSError as exc:
            if not os.path.isdir(folder):
                # 真的建不出來（權限、磁碟、路徑太長），不是撞名。
                _say("error", "產物資料夾建不出來：%s（%s）",
                     (folder, getattr(exc, "strerror", exc)))
                return None, False, leaf
            # 撞名，換下一個。

    _say("error", "%s 底下 %s 已經有 %d 個同名的了，放棄",
         (day_dir, leaf, DIR_COLLISION_LIMIT))
    return None, False, leaf


def _write_runs_index(record):
    """往日期那一層的 runs.jsonl 附加一行。

    一行一個 JSON 物件（JSON Lines）而不是一個大陣列：附加一行不必讀回整個
    檔案，兩次執行同時結束也不會把對方的內容切掉。
    """
    if not RUNS_INDEX_NAME:
        return
    folder = _day_dir()
    if not folder:
        return
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with open(os.path.join(folder, RUNS_INDEX_NAME), "a",
                  encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except (IOError, OSError) as exc:
        _say("warn", "寫不進 %s（%s）",
             (RUNS_INDEX_NAME, getattr(exc, "strerror", exc)))


def _read(path):
    """讀一個 UTF-8 檔，讀不到回空字串。"""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except (IOError, OSError, UnicodeDecodeError) as exc:
        _say("error", "讀不到 %s（%s）", (path, getattr(exc, "strerror", exc)))
        return ""


def run(run_all):
    """host 模式的一次完整執行。回傳值就是行程的回傳值。"""
    global _run_id, _run_leaf, _run_day

    del _errors[:]              # 一個行程跑一次，但測試會連跑好幾輪。
    _log_pending[:] = []
    _close_run_log()

    payload = _fa.payload()
    issue_key = _fa.issue_key(payload)
    log_path = _fa.log_file()

    # 這一次的名字。**要在第一行訊息之前定下來** —— 不然開頭那幾行沒有 id，
    # 而開頭正是「單號是什麼、log 在哪」這些最該認得出來的訊息。
    #
    # 資料夾也在這裡就佔好，理由同上：撞名時實際用的是 -2，run id 要跟著改，
    # 所以得在任何一行訊息出去之前就知道最後用的是哪一個名字。
    started = datetime.datetime.now()
    issue_name = _safe_name(issue_key, RUN_NO_ISSUE)
    _run_day = started.strftime("%Y%m%d")
    fields = {"date": _run_day,
              "time": started.strftime("%H%M%S"),
              "issue": issue_name}
    _run_leaf = RUN_LEAF_FORMAT.format(**fields)
    _run_id = RUN_ID_FORMAT.format(**fields)

    out_dir, temporary, leaf = _out_dir(_run_leaf)
    if out_dir is None:
        return 1
    if leaf != _run_leaf:
        # 撞名讓了路，名字跟著走 —— log 上那個字串必須就是資料夾的名字。
        # 撞名的名字一定是「原本的名字 + -N」，所以多出來的那一段直接接上去。
        _run_id += leaf[len(_run_leaf):]
        _run_leaf = leaf

    _open_run_log(out_dir)

    if LOG_ISSUE_KEY:
        _say("info", "單號     : %s", (issue_key,))
    _say("info", "產物     : %s", (out_dir,))

    if not log_path or not os.path.isfile(log_path):
        _say("error", "fa_helper.log_file() 給的不是一個檔案：%r", (log_path,))
        # 索引照寫 —— 「這一次失敗了」正是之後要查的事，少一行等於這一次在
        # 索引上不存在。
        _write_runs_index(_run_record(started, issue_key, log_path or "",
                                      out_dir, 1,
                                      getattr(run_all, "REPORT_NAME",
                                              "03_report.json")))
        _close_run_log()
        return 1

    argv = [log_path, "--out-dir", out_dir]
    if HOST_VERBOSE:
        argv.append("-v")

    # 那四支都是 argparse + `return 整數`，所以把 argv 擺好再叫 main() 和跑
    # 一次命令列等價。
    old_argv, old_stdout = sys.argv, sys.stdout
    sys.argv = ["add_analysis_note.py"] + argv
    sys.stdout = _ToLog()
    try:
        code = run_all.main()
    except SystemExit as exc:
        # 那幾支有些致命錯誤是 raise SystemExit("訊息")。跑命令列時那會印訊息
        # 並回 1，這裡要把同一件事做出來。
        code = exc.code
        if isinstance(code, str):
            _say("error", "%s", (code,))
            code = 1
        elif code is None:
            code = 0
    finally:
        # emit 之前一定要換回來：那個系統的 emit() 可能自己就是往 stdout 寫，
        # 頂著 _ToLog 的話結果會被當成 log 送掉。
        sys.stdout.flush()
        sys.stdout = old_stdout
        sys.argv = old_argv

    try:
        code = int(code)
    except (TypeError, ValueError):
        code = 1

    note_name = getattr(run_all, "NOTE_NAME", "04_note.txt")
    note = _read(os.path.join(out_dir, note_name)) if code == 0 else ""

    if code == 0 and note:
        _fa.emit(note)
    else:
        if code == 0:
            # 四步都回 0 卻沒有東西可以 emit —— run_all 自己會擋這種情況
            # （_produced），走到這裡表示檔案在那之後不見了。
            _say("error", "四步都過了，但 %s 是空的或讀不到 —— 沒有東西可以 "
                          "emit，所以回非 0。", (note_name,))
            code = 1
        if HOST_EMIT_ON_FAIL:
            _fa.emit(_fail_text(code))

    _write_runs_index(_run_record(
        started, issue_key, log_path, out_dir, code,
        getattr(run_all, "REPORT_NAME", "03_report.json")))

    if temporary and CLEAN_UP:
        _close_run_log()
        shutil.rmtree(out_dir, ignore_errors=True)
    elif temporary:
        _say("info", "那四個檔案留在 %s（CLEAN_UP = False）", (out_dir,))

    _close_run_log()
    return code


def _run_record(started, issue_key, log_path, out_dir, code, report_name):
    """runs.jsonl 那一行。欄位全部來自手上已經有的東西，不另外算。

    報告 JSON 讀不到（分析那一步就失敗了，最常見的情形）時，只有 log 那半邊
    會有值 —— 那一行照樣要寫出來，因為「這一次失敗了」正是要查的事。
    """
    record = {
        "run": _run_id,
        "start": started.strftime("%Y-%m-%dT%H:%M:%S"),
        "secs": round((datetime.datetime.now() - started).total_seconds(), 1),
        "issue": issue_key or "",
        "log": log_path,
        "code": code,
        "dir": out_dir,
    }
    record.update(_report_fields(out_dir, report_name))
    return record


def _report_fields(out_dir, report_name):
    """從 03_report.json 挖幾個好查的欄位。讀不到就回空的 —— 不是錯。"""
    try:
        with open(os.path.join(out_dir, report_name), "r",
                  encoding="utf-8") as handle:
            report = json.load(handle)
    except (IOError, OSError, ValueError):
        return {}

    if not isinstance(report, dict):
        return {}

    out = {}
    section = report.get("section")
    if isinstance(section, dict):
        out["section"] = section.get("name") or ""

    result = report.get("test_result")
    if isinstance(result, dict) and result.get("present"):
        out["test_result"] = result.get("verdict") or ""

    verdict = report.get("verdict")
    if isinstance(verdict, list) and verdict:
        first = verdict[0]
        if isinstance(first, dict):
            out["case_id"] = first.get("case_id") or ""

    extracts = report.get("extracts")
    if isinstance(extracts, list):
        out["extracts"] = len(extracts)

    return out
