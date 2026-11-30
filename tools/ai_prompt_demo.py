#!/usr/bin/env python3
"""最小可執行的「直接試打 AI」範例。

這支不是建置步驟，也不是 Qt 那條呼叫管線的一部分 —— 它只是讓你在命令列上
用 repo 既有的 AI 模組（scripts/script_utils/ai_utils.py）問一句話、把回覆印出來，
用來確認端點、shareCode 與金鑰到底通不通。

    pip install requests
    python tools/ai_prompt_demo.py
    python tools/ai_prompt_demo.py "幫我用一句話說明什麼是 code review"

API 呼叫、重試、退避、回覆取值全部交給 ai_utils，這裡一行都不重寫。
"""

import os
import sys

# ===========================================================================
# ⚠️ 設定區：以下都寫死，請改成你自己的值
# ===========================================================================

# 連線字串，形狀是 `provider:端點:shareCode`（provider 可省略）。
# 拆解規則見 ai_utils.split_connection()：端點 path 裡的**第一個**冒號之後
# 整段都是 shareCode。這一串就是設定檔裡 Api_URL 的值。
AI_CONNECTION = "openai:https://ai.example.com/api/external/v1/chat:PUT_YOUR_SHARE_CODE_HERE"

# 金鑰。這個服務以 X-Api-Key 標頭認證（見 ai_utils._headers）；
# 服務不需要金鑰時留空字串即可。
AI_API_KEY = "PUT_YOUR_API_KEY_HERE"

# 自簽憑證的地端服務要設 False，否則 SSL 驗證會先失敗。
AI_VERIFY_SSL = False

# 等 AI 回覆的秒數。問一句話用不到預設的 120 秒。
AI_TIMEOUT_SECONDS = 60

# 連線層重試次數（逾時、斷線、429、5xx 才重試）。
AI_RETRIES = 1

# 沒給命令列參數時用的內建 prompt。
DEFAULT_PROMPT = "請用繁體中文、一句話說明什麼是 merge request。"

# ===========================================================================
# 設定區結束
# ===========================================================================


# 讓 `from script_utils import ai_utils` 找得到 —— scripts/ 不是安裝進去的套件，
# 要自己把它掛上 sys.path。
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_REPO_ROOT, "scripts"))

from script_utils import ai_utils          # noqa: E402  （掛好路徑才 import）


def main():
    # 命令列第一個參數當 prompt；沒給就用內建那一句。
    prompt = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PROMPT

    # 連線字串由 ai_utils 拆成三段，問 AI 用的就是這裡拆出來的 url 與 share_code。
    provider, url, share_code = ai_utils.split_connection(AI_CONNECTION)

    print("provider : %s" % (provider or "(未指定)"))
    print("端點     : %s" % url)
    # shareCode 是這個服務唯一的憑證，只印長度不印值。
    print("shareCode: %d 字元" % len(share_code))
    print("prompt   : %s" % prompt)
    print("-" * 60)

    try:
        reply = ai_utils.ask(
            url, prompt,
            share_code=share_code,
            api_key=AI_API_KEY,
            timeout=AI_TIMEOUT_SECONDS,
            retries=AI_RETRIES,
            verify_ssl=AI_VERIFY_SSL,
        )
    except ai_utils.AiError as exc:
        # AiError 帶 code（AI_401、AI_429…），失敗時那是最有用的一段。
        print("AI 呼叫失敗（%s）：%s" % (getattr(exc, "code", "AI"), exc),
              file=sys.stderr)
        return 1

    print(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
