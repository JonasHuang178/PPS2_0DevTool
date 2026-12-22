#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""variadic_tables —— 一個指令跑完 Variadic Table 那兩步。

    收表  get_variadic_tables.py   Confluence 那一頁 → variadic_tables.json
    跑圖  run_variadic_tables.py   那一份 JSON + 一份 log → 一堆 PNG

這一支只做一件事：**依序叫那兩支，第一步沒成就不要跑第二步**。解析、比對、
挑列、組指令全部不在這裡 —— 那些是那兩支自己的事，這裡一行都不重複。

## 為什麼是三個檔，不是把兩支併成一支

兩支要的東西不一樣：收表那一支要 Confluence 的網址和權杖（它有自己的
`get_variadic_tables.conf`），跑圖那一支**完全不碰憑證**，只要一份 log 和
那兩支消費腳本。併成一支的話，每一次只想重畫一張圖都得先過一遍憑證那一段，
而「頁面沒改、只是換一份 log」才是日常。

所以這裡維持三個檔，而且這一支是**薄的**：它不認得頁面的格式，也不認得
log 的格式，壞掉的時候看訊息就知道是哪一步，不必猜。

## 為什麼用子行程，不 import

和 `run_variadic_tables.py` 叫那兩支消費腳本同一個理由：

* 一步爆掉不會拖累另一步，也不會把半個行程的全域狀態留給下一步 —— 那兩支
  的設定都在模組層（`PAGE_ID`、`OUTPUT_JSON`、`SCRIPT_DIR`…），同一個行程裡
  跑兩支就得互相提防對方改了什麼。
* 印出來的每一行都可以直接貼到終端機上重跑。`--dry-run` 就是這樣用的。
* 這一支因此不需要 import 那兩支的任何東西，它們的介面只有「命令列」這一個。

## 旗標怎麼分

這一支**自己只認四個**，其餘原樣轉給跑圖那一支：

    --page / --file   轉給收表那一步（要讀哪一頁、或離線解析存下來的 storage）
    --json            中間那份 JSON 放哪；兩步都會收到
    --reuse           跳過收表，直接用現有的那一份
    -v                兩步都轉

    其他全部          原樣接在跑圖那一步後面（--log、--script-dir、--only、
                      --all-patterns、--png-only、--list、--dry-run…）

這樣分是因為收表那一支的旗標只有三個、跑圖那一支有十幾個 —— 少的那邊明著
列出來，多的那邊整包轉過去，兩邊都不必在這裡跟著維護一份。打錯的旗標會被
跑圖那一支的 argparse 擋下來，訊息指得出是哪一個。

## 中間那份 JSON

不給 `--json` 的話兩步各用各的預設，而那兩個預設**本來就是同一個檔**
（兩支的設定區都寫 `variadic_tables.json`，相對於腳本所在的資料夾）。改過
其中一邊的人要給 `--json`，不然第二步會讀到舊的那一份。

產物刻意留著不刪：事後要回頭看那一頁到底解出什麼，`--list` 還讀得到。

## 退出碼

    0   兩步都好
    1   跑完了，但有事情沒做成（收表解出來的那一份不完整，或跑圖有幾次失敗）
    2   根本沒跑成（收表那一步就掛了，第二步不會跑）

收表那一步回 1 是「產出來了但不完整」，所以照樣往下跑 —— 那一份裡解得開的
部分還是能用，而跑圖那一支會把產物裡記著的每一條毛病當 WARN 印出來。
"""

import argparse
import os
import shlex
import subprocess
import sys


# ===========================================================================
# 設定區
# ===========================================================================

# script_utils 在哪。留空＝這個檔案的上一層底下的 scripts/。和那兩支的設定區
# 同一個名字、同一個意思 —— 這一支只用它的 logger，為的是三支的訊息在同一個
# debug console 裡長得一樣。
UTILS_PATH = ""

# 那兩支在哪。留空＝這個檔案旁邊。
SCRIPTS_PATH = ""

GET_SCRIPT = "get_variadic_tables.py"
RUN_SCRIPT = "run_variadic_tables.py"

# 子行程用哪一個 python。留空＝跑這一支的那一個。
PYTHON = ""


_HERE = os.path.dirname(os.path.abspath(__file__))

sys.path.insert(0, UTILS_PATH or os.path.join(os.path.dirname(_HERE),
                                               "scripts"))

from script_utils import logger                     # noqa: E402


def script_path(name):
    return os.path.join(SCRIPTS_PATH or _HERE, name)


def step(number, title, argv):
    """跑一步。回它的退出碼；叫不動回 2。

    不接管子行程的輸出 —— 那兩支自己印的訊息（走 stderr）才是使用者要看的
    東西，攔下來再印一次只會讓時間順序亂掉。
    """
    shown = " ".join(shlex.quote(one) for one in argv)
    logger.info("第 %d 步 %s：%s" % (number, title, shown))

    try:
        return subprocess.call(argv)
    except OSError as exc:
        logger.error("叫不動 %s：%s" % (argv[1], exc))
        return 2


def main():
    parser = argparse.ArgumentParser(
        description="一個指令跑完：Confluence 那一頁 → JSON → 那幾張 PNG",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""這一支自己只認下面這幾個旗標，其餘原樣轉給 %s。

例：
  %%(prog)s --log run.log
  %%(prog)s --log run.log --script-dir ../info-tab/scripts/log_info/log_script
  %%(prog)s --file page.xml --log run.log --dry-run
  %%(prog)s --reuse --log run.log --only highlight
""" % RUN_SCRIPT)
    parser.add_argument("--page", help="轉給收表那一步：改讀別的頁面 id")
    parser.add_argument("--file", help="轉給收表那一步：離線解析存下來的"
                                      " storage 檔，不連線")
    parser.add_argument("--json", help="中間那份 JSON 放哪（兩步都會收到）；"
                                      "不給就用那兩支設定區的預設")
    parser.add_argument("--reuse", action="store_true",
                        help="跳過收表那一步，直接用現有的那一份 JSON")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="連 DEBUG 也印（兩步都轉）")
    args, rest = parser.parse_known_args()

    if args.verbose:
        logger.set_verbose(True)
    python = PYTHON or sys.executable

    # 先擋掉「忘了給 --log」：不擋的話會先去 Confluence 跑一趟，等了三十秒
    # 才聽到第二步說「要給 --log」。--list 不需要 log，所以放行。
    if not any(one in ("--log", "--list") or one.startswith("--log=")
               for one in rest):
        parser.error("要給 --log（只想看產物裡有什麼就加 --list）")

    missing = [name for name in (GET_SCRIPT, RUN_SCRIPT)
               if not os.path.isfile(script_path(name))]
    if missing:
        logger.error("%s 裡找不到：%s"
                     % (SCRIPTS_PATH or _HERE, "、".join(missing)))
        logger.error("這一支只是依序叫那兩支，它們要和它在同一個資料夾"
                     "（或改設定區的 SCRIPTS_PATH）。")
        return 2

    first = 0

    if args.reuse:
        logger.info("第 1 步 收表：跳過（--reuse）")
    else:
        argv = [python, script_path(GET_SCRIPT)]
        if args.page:
            argv += ["--page", args.page]
        if args.file:
            argv += ["--file", args.file]
        if args.json:
            argv += ["-o", args.json]
        if args.verbose:
            argv += ["-v"]

        first = step(1, "收表", argv)
        if first == 2:
            logger.error("收表那一步沒跑成，第 2 步不跑了 —— 沒有產物可以餵。")
            return 2
        if first:
            # 「產出來了但不完整」。往下跑，但要講一聲：跑圖那一支會把產物裡
            # 記著的每一條毛病當 WARN 印出來，使用者看到的會是那些。
            logger.warn("收表那一步回了 %d：產物出來了，但那一頁有解不開的地方。"
                        "下面跑的是解得開的那部分。" % first)

    argv = [python, script_path(RUN_SCRIPT)]
    if args.json:
        argv += ["--json", args.json]
    if args.verbose:
        argv += ["-v"]
    argv += rest

    second = step(2, "跑圖", argv)

    # 收表不完整（1）而跑圖成功（0）的時候回 1，不回 0 —— 那一份本來就少了
    # 東西，回 0 等於說「全都做到了」。
    code = max(first, second)
    logger.info("收表回 %d、跑圖回 %d，這一次回 %d" % (first, second, code))
    return code


if __name__ == "__main__":
    sys.exit(main())
