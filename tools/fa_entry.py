#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""那個系統上的入口：沒有命令列、logger 失效、結果走 fa.emit()。

它只會跑 `python add_note.py`，一個參數都不給。所以要分析哪一份 log 不能從
argv 來，得問它；訊息不能走 stderr（logger 在那邊失效），得交給它的
fa.log()；結果不能走 stdout，得交給它的 fa.emit()。

這一支只做那三件轉接，流程本身（run_all 的四步）一行都不用改：

    1. fa_helper 匯入得到，就是「在那個系統上」      → host 模式
    2. 把 script_utils.logger 換成轉去 fa.log() 的同名模組
    3. 組出 run_all 要的 sys.argv（log 路徑 + --out-dir）
    4. 跑完把 note.txt 讀起來交給 fa.emit()

本機跑（`python add_note.py mylog.log`）匯入不到 fa_helper，這一支就什麼都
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

import os
import shutil
import sys
import tempfile
import types


# ===========================================================================
# 對接區
# ===========================================================================

# 匯入得到這個名字就算「在那個系統上」。匯入不到就是本機，照命令列走。
HOST_MODULE = "fa_helper"

# 四個產物（log.json、rules.json、report.json、note.txt）寫到哪。
# 空字串＝每一次跑都開一個臨時資料夾。
#
# 名字和 run_all 的 OUT_DIR 刻意不同：單一檔最上面那個設定區一個名字只能
# 搬到一支去。刻意不用 run_all 的預設（腳本自己旁邊）：那個系統上的腳本資料夾可能是唯讀
# 的，而且同一支可能同時跑好幾個單號 —— 共用一個資料夾的話，每一步都會先刪掉
# 舊檔再寫，兩個單號互相蓋掉對方的 rules.json，而且沒有人會喊。
HOST_OUT_DIR = ""

# 跑完要不要把那個臨時資料夾刪掉。
#   False  留著，並且把路徑 log 出來（預設）—— 出事的時候那四個檔案是唯一
#          的線索，而「成功了才刪」會剛好在最需要它們的時候刪掉
#   True   刪掉
CLEAN_UP = False

# 要不要打開 DEBUG（等於命令列的 -v）。
HOST_VERBOSE = False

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


def _say(level, msg, args=()):
    """一行訊息轉給 fa.log()，回那一行組好的文字。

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
    _fa.log("%s%s" % (LEVEL_MARKS.get(level, ""), text))
    return text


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
        # 等級沒開就不要組字串，也不要送出去 —— 那個系統只有一種等級，
        # DEBUG 全送的話它的畫面會被淹掉。
        if verbose[0]:
            _say("debug", msg, args)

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

    不直接丟掉：format_report_note 會把那段文字 print 出來（分開跑的時候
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


def _out_dir():
    """(資料夾, 是不是臨時的)。開不出來回 (None, False)。"""
    if HOST_OUT_DIR:
        if not os.path.isdir(HOST_OUT_DIR):
            try:
                os.makedirs(HOST_OUT_DIR)
            except OSError as exc:
                _say("error", "HOST_OUT_DIR 建不出來：%s（%s）",
                     (HOST_OUT_DIR, getattr(exc, "strerror", exc)))
                return None, False
        return HOST_OUT_DIR, False

    try:
        return tempfile.mkdtemp(prefix="add_note-"), True
    except OSError as exc:
        _say("error", "開不出臨時資料夾：%s", (getattr(exc, "strerror", exc),))
        return None, False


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
    del _errors[:]              # 一個行程跑一次，但測試會連跑好幾輪。

    payload = _fa.payload()
    issue_key = _fa.issue_key(payload)
    log_path = _fa.log_file()

    if LOG_ISSUE_KEY:
        _say("info", "單號     : %s", (issue_key,))

    if not log_path or not os.path.isfile(log_path):
        _say("error", "fa_helper.log_file() 給的不是一個檔案：%r", (log_path,))
        return 1

    out_dir, temporary = _out_dir()
    if out_dir is None:
        return 1
    _say("info", "產物     : %s", (out_dir,))

    argv = [log_path, "--out-dir", out_dir]
    if HOST_VERBOSE:
        argv.append("-v")

    # 那四支都是 argparse + `return 整數`，所以把 argv 擺好再叫 main() 和跑
    # 一次命令列等價。
    old_argv, old_stdout = sys.argv, sys.stdout
    sys.argv = ["add_note.py"] + argv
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

    note_name = getattr(run_all, "NOTE_NAME", "note.txt")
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

    if temporary and CLEAN_UP:
        shutil.rmtree(out_dir, ignore_errors=True)
    elif temporary:
        _say("info", "那四個檔案留在 %s（CLEAN_UP = False）", (out_dir,))

    return code
