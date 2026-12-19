#!/usr/bin/env python3
"""Confluence Report Function：Normal_FW_Compare。

和 Jira 版的 Normal_FW_Compare 是雙胞胎 —— 同樣的欄位、同樣的排序與超連結。差別只有
**分頁怎麼做**：Jira 用 jeditor 的分頁（Jira 自己的 CSS 與 JS），這一份自己
帶 CSS，用 radio + label 做，**不用 JavaScript**（HTML 巨集常常會把 script
濾掉，而 CSS 濾不掉）。

產出的是一整塊 HTML，**貼進 Confluence 的 HTML 巨集**（編輯頁面 → 插入
HTML 巨集 → 把整段貼進巨集內容）。直接貼進頁面不行：Confluence 會把它當成
純文字。所有 CSS 選擇器都掛在最外層那個 id（REPORT_ID）底下；同一頁要貼兩份
報告時，第二份要換一個 REPORT_ID。

**同一隻 pattern 跑過很多個 FW 版本**時用的那一份。Normal 的前提剛好相反
（同一個 FW、很多隻 pattern），所以兩邊的「一樣」與「不一樣」整個對調：

                    Normal              Normal_FW_Compare
    必須一樣        FW 版本             pattern 的 binary（branch / SHA）
    各份不同        pattern             FW 版本
    分頁依據        category            pattern 名稱
    每一列          一隻 pattern        一個 FW 版本

產出兩段接在一起的 HTML，貼進 Jira 的描述欄：

    Total Info   一張兩欄表（列由 TOTAL_ROWS 決定），上面一個日期標題
    Tab Info     jeditor 分頁，一隻 pattern 一個分頁，每個分頁一張表
                 （欄由 COLUMNS 決定），最後一列是那隻 pattern 的總執行時間

**不檢查 Device Info 的 Version / Minor** —— 那正是這份報告要攤開來比的東
西。改成檢查 branch / SHA：拿不同版本的 pattern binary 跑出來的結果擺在
同一張表上比，比出來的差異分不清是 FW 造成的還是 pattern 改過造成的。

一批裡混了好幾隻 pattern 不是錯誤，一隻一個分頁 —— 一次整理「這三隻在這
五個 FW 上各自如何」是合理的要求，而分頁本來就是為了這種事。

解析不出內容的 log 是錯誤，不是略過 —— 它沒有 FW 版本可以歸、沒有時間可以
加總，默默跳過的話報告會少一列，而少的是哪一份沒有任何地方說得出來。

## 三種超連結

| 欄位 | 連到哪裡 | 來源 |
|---|---|---|
| Tool branch | GitLab 的分支頁面 | 設定檔的 `Gitlab_Server_URL` + 專案路徑 |
| Tool SHA | GitLab 的 commit 頁面 | 同上（`-dirty` 會去掉） |
| Pattern | Jira 上那個 pattern 的 Test Case | 下面的 `NAME_TERM_JQL` 加上種類與名稱比對 |
| Version | Jira 上那一版的單 | 同一次查詢，加上標題結尾比對 |

GitLab 的連結還需要**專案路徑**：對話框 Export Argument 裡的 `Gitlab Repo Path`
那一格。那一格的預設值是最上面的 `GITLAB_REPO_PATH`，使用者可以當場改掉；空的
話就不產生那兩個連結。

**查不到就不放連結，欄位照樣顯示文字**：Jira 上沒有那張單是正常的結果，不是
錯誤。設定檔沒設 Jira / GitLab 時也一樣 —— 報告本身不依賴它們。

真正呼叫失敗（權杖過期、連不上）會讓整份報告失敗，那是設定壞了，不是資料。
"""

import collections
import datetime
import re

# --- 要連到哪個 GitLab 專案 ------------------------------------------------
#
# pattern 原始碼的專案路徑，也就是 GitLab 網址 `https://<伺服器>/` 後面那一段
# （`群組/專案`）。**留空就不產生 Tool branch / Tool SHA 的超連結**，欄位照樣
# 顯示文字。
#
# 下面這個常數是**畫面上那一格的預設值**：對話框開啟時工具會讀這一行，把值
# 填進 Export Argument 的 `Gitlab Repo Path`。使用者可以當場改掉，最後用的
# 一定是那一格裡的字 —— 這一行只決定它一開始長什麼樣。
#
# 名稱固定叫 GITLAB_REPO_PATH，每個樣式都一樣 —— 工具要先知道去找什麼。
GITLAB_REPO_PATH = ""


# --- Total Info ------------------------------------------------------------

# 兩欄的寬度，與使用者提供的版型一致。
TOTAL_LABEL_WIDTH = "15%"
TOTAL_VALUE_WIDTH = "85%"
TOTAL_LABEL_BG    = "#ecf0f1"
TOTAL_VALUE_BG    = "#ffffff"

# 一列一個 (左欄顯示的名稱, 取值的名字)。**增刪、改名、調順序都改這裡。**
#
# 左邊那一欄純粹是顯示用的字，想叫什麼都可以；右邊那個名字要在下面的
# TOTAL_VALUES 裡找得到，找不到會在產報告時就報錯並指名是哪一列 —— 打錯字
# 的話那一列會變空白，而空白在報告上看起來像「這份 log 沒有這個資訊」。
TOTAL_ROWS = (
    ("Tool branch",          "branch"),
    ("Tool SHA",             "sha"),
    ("Pattern",              "patterns"),
    ("FW Package Version",   "fw_versions"),
    ("Total Execution Time", "execution_time"),
    ("Total Passed",         "total_passed"),
)

# --- Tab Info --------------------------------------------------------------

# 一欄一個 (標題, 寬度, 對齊, 取值的名字)。寬度加起來是 100%。
#
# 標題一份、取值一份的話，中間插一欄只改了其中一邊，整張表會從那一欄開始
# 錯開一格，而那種錯位在 Jira 上才看得到。取值的名字要在下面的 COLUMN_VALUES
# 裡找得到，找不到會在產報告時就報錯並指名是哪一欄。
#
# 第二欄是 FW 版本不是 pattern 名稱 —— 同一個分頁裡 pattern 都一樣，再放一
# 次等於整欄重複同一個字。pattern 的版本留著：同一隻 pattern 在不同 FW 上
# 跑的時候換過版本是常有的事，而那會讓「差異是 FW 造成的」這個結論不成立。
COLUMNS = (
    ("#",               "4%",  "center", "number"),
    ("FW Package Version", "22%", "left",   "fw_version"),
    ("Pattern Version", "8%",  "center", "pattern_version"),
    ("Execution Time",  "8%",  "center", "execution_time"),
    ("Result",          "6%",  "center", "result"),
    ("Comment",         "52%", "center", "comment"),
)

# 最後一列（每個分頁的總計）要把總時間放在哪一欄。認的是上面那個取值的名字，
# 不是標題 —— 標題改名之後總計不該就這樣掉到別的地方去。
TOTAL_COLUMN = "execution_time"

HEADER_BG = "#f1c40d"
DATA_BG   = "#ffffff"
BLANK_BG  = "#ffffff"

CELL_BORDER = "border-width:0px 1px 1px 0px;"

# 判定的顏色。認不得的判定不上色 —— 上了色等於宣稱我們看得懂它。
RESULT_COLORS = {"PASS": "#16a085", "FAIL": "#c0392b"}

# 沒有判定時顯示的字。解析不出來的 log 在更前面就擋掉了，這裡會遇到的是
# 「log 完整但判定抓不到」。
NO_RESULT = "-"

# 判定字串。log 裡就是這兩個字，寫成常數是為了不要在幾個地方各打一次。
PASSED_VERDICT = "PASS"

# Total Info 幾個欄位的格式。
NAME_JOIN          = "、"
FW_VERSIONS_FORMAT = "{count}（{versions}）"
TOTAL_PASSED_FORMAT = "{passed}/{total}({rate}%)"

# 勾了 Only failed log 時接在 Total Passed 後面。手上只剩 FAIL 的那幾份，
# 算出來的通過率當然是 0 —— 不講的話，讀報告的人會以為整輪都沒過。
ONLY_FAILED_NOTE = " (only failed log)"

# --- Jira 查詢 -------------------------------------------------------------
#
# **一次匯出只送一句 JQL**（名稱太多時分成幾句）：把所有 pattern 名稱用 OR
# 串起來一次撈回來，再在本地分辨哪一筆是 Test Case、哪一筆是某一版。
#
#     Summary ~ "A" OR Summary ~ "B" OR Summary ~ "C"
#
# 原本是一個 pattern 送兩句，二十份 log 就是四十趟 —— 慢，而且 Jira 的搜尋
# 是整台機器共用的資源。改成這樣之後，不論幾份 log 都只有一兩趟。
#
# 能合成一句，是因為 Test Case 那一組是「名稱撈回來的那一堆」的子集合：
# 版本那一句本來就要整堆，Test Case 只是再多一個 issuetype 的條件，而那個
# 條件在本地判就好。分開送的話，同一批資料會被撈兩次。
#
# 引號內的值會先去掉雙引號（JQL 沒有跳脫字元可用，pattern 名稱裡混進一個
# 雙引號會讓整句語法錯誤，而錯誤訊息是 Jira 回的、看不出跟 pattern 有關）。

# 一個名稱一段，用 JQL_JOIN 串成一句。
NAME_TERM_JQL = 'Summary ~ "{name}"'
JQL_JOIN      = " OR "

# 一句 JQL 最多塞幾個名稱。JQL 走的是網址參數，太長會被伺服器或中間的代理
# 擋下來（而那種錯誤看起來像「Jira 掛了」）。超過就分成幾句。
JQL_BATCH_SIZE = 25

# 一次匯出最多收幾筆 issue。名稱很常見（`RDT`）時 `~` 會撈回一大堆，沒有
# 上限的話這一步會翻頁翻到天荒地老。
JQL_MAX_ISSUES = 2000

# Pattern 那一欄連到的單：**本地**挑出這個種類、而且標題含有 pattern 名稱的。
#
# 名稱用「標題含有」比對，比 Jira 的 `~` 嚴格 —— `~` 會斷詞，`PPS2_E27T_RDT`
# 可能撈回只對上其中一個詞的單，連過去是另一個 pattern 的單比沒有連結更糟。
TEST_CASE_ISSUE_TYPE = "Test Case"

# Version 的標題要長成這樣（`*` 代表前面可以是任意字串，後面必須完全相符）：
#
#     <任意字串><Pattern Name> <版本號>
#
# 版本號原樣用 —— log 裡就是 `v1.4.2`，自己再補一個 v 會變成 `vv1.4.2`。
#
# 「完全相符」是刻意的 —— `~` 是模糊比對，Jira 會把 `PPS2_E27T_RDT v1.4.2`
# 與 `PPS2_E27T_RDT v1.4.20` 一起撈回來，連錯版本比沒有連結更糟。
VERSION_SUMMARY_FORMAT = "{name} {version}"

# 查回來要哪些欄位。created 用來在多筆之中挑最新的那一筆，issuetype 用來
# 在本地分辨哪幾筆是 Test Case。
JIRA_FIELDS = "summary,created,issuetype"

# 最外層那個 div 的 id，也是 CSS 選擇器與 radio 名稱的字首。
#
# 固定字串 —— 同一批 log 重跑兩次得到同一份 HTML，比對兩份報告時才不會每
# 一行都顯示有差異。**同一頁要貼兩份報告時，第二份改掉這個字**。
REPORT_ID = "pps2r1"

# 分頁的樣式。只有分頁需要 CSS，表格仍然用行內樣式（和 Jira 版同一份程式，
# 兩邊才不會分頭長）。`%(id)s` 由 build_report 帶入 REPORT_ID。
TAB_CSS = """
#%(id)s .tabs { margin-top: 14px; }
#%(id)s .tabs > input { position: absolute; opacity: 0; width: 0; height: 0; }
#%(id)s .tabs > label { display: inline-block; padding: 6px 14px; margin-right: 2px;
    border: 1px solid #c7ccd1; border-bottom: none; background: #f4f5f7; cursor: pointer; }
#%(id)s .tabs > input:checked + label { background: #ffffff; font-weight: bold; }
#%(id)s .tabs > .panel { display: none; border: 1px solid #c7ccd1; padding: 8px; }
"""

# 一個分頁一條「選到第幾個就顯示第幾個面板」。寫成迴圈產生而不是寫死幾條：
# 分頁的數量是 log 決定的。
TAB_RULE = ("#%(id)s .tabs > input:nth-of-type(%(index)d):checked ~ .p%(zero)d"
            " { display: block; }\n")


def build_report(inputs):
    document = inputs["export"]

    logs = document["logs"]
    if not logs:
        raise ValueError("沒有 log 可以整理")

    unparsed = [entry["file"]["path"] for entry in logs if not entry["parsed"]]
    if unparsed:
        raise ValueError("這幾份 log 解析不出內容，無法整理進報告：%s"
                         % "、".join(unparsed))

    total_seconds = sum(_seconds_of(entry) for entry in logs)

    gitlab = inputs.get("gitlab")

    # 用畫面上那一格的值。空的就不產生那兩個連結 —— 工具已經把常數當成預設
    # 值填進那一格了，空的代表使用者把它清掉，那是一個決定。
    #
    # 沒有畫面的 CLI 呼叫拿不到那一格，所以那裡（而且只有那裡）退回常數。
    repo_path = (inputs.get("gitlab_repo_path") or "").strip()
    if "gitlab_repo_path" not in inputs:
        repo_path = GITLAB_REPO_PATH

    links = _JiraLinks(inputs.get("jira"),
                       [entry["info"]["pattern"]["name"] for entry in logs])

    categories = _categories(logs)

    parts = ['<div id="%s">' % REPORT_ID,
             "<style>%s</style>" % _tab_css(len(categories)),
             _total_info(logs, total_seconds, gitlab, repo_path,
                         links, inputs.get("only_failed")),
             _tab_info(categories, links),
             "</div>"]
    return _readable("".join(parts))


def _tab_css(count):
    """分頁的樣式，加上每一個分頁各自的那一條顯示規則。"""
    css = TAB_CSS % {"id": REPORT_ID}
    for index in range(count):
        css += TAB_RULE % {"id": REPORT_ID, "index": index + 1, "zero": index}
    return css


# ---------------------------------------------------------------------------
# 一致性
# ---------------------------------------------------------------------------
#
# **一條都不卡。** 這份報告的三個軸都允許不同：FW 版本（那正是要比的東西）、
# pattern（一隻一個分頁）、以及 pattern binary 的 branch / SHA（一批 log
# 本來就可能是幾次建置分別跑出來的）。
#
# 唯一擋下來的是「有 log 解析不出內容」（在 build_report 裡），因為那一份
# 沒有版本可以歸、沒有時間可以加總。
#
# 不一樣的東西用**列出來**代替擋下來：Total Info 的 Tool branch / Tool SHA
# 有幾個就列幾個，讀報告的人看得見這批不是同一份 binary 跑的。


def _fw_version_of(entry):
    """那一份 log 的 FW 版本：Device Info 的 `Version-Minor`。

    兩個都空的時候回空字串而不是一個光禿禿的 `-` —— 那一格的意思是「這份
    log 沒讀到版本」，而 `-` 看起來像是版本號的一部分。
    """
    device = entry["info"]["device"]
    version, minor = device["version"], device["minor"]
    if not version and not minor:
        return ""
    return "%s-%s" % (version, minor)


def _unique(values):
    """去掉空值與重複，照自然順序排 —— EDFM10.3 排在 EDFM11.0 前面。"""
    return sorted(set(value for value in values if value), key=_natural_key)


# 這幾個標籤前面換行。產出的 HTML 要讓人在工具的結果視窗裡看得懂（一整段
# 擠成一行的話，使用者沒辦法確認自己複製的是不是對的東西），而 HTML 裡**
# 標籤之間的空白不會被算進內容**，所以這麼做不影響貼進 Jira 的結果。
#
# 只在標籤「之間」換行，不碰標籤裡面：`<td>` 與它的文字之間插一個換行，
# 在某些版面會多出一個空格。
_LINE_BREAK_BEFORE = ("<p ", "<table ", "<tbody>", "</tbody>", "</table>",
                      "<tr>", "</tr>", "<td ", "<div ", "</div>")


def _readable(html):
    """在標籤之間加換行，讓這段 HTML 在結果視窗裡讀得出結構。"""
    for tag in _LINE_BREAK_BEFORE:
        html = html.replace(tag, "\n" + tag)
    return html.lstrip("\n")


# ---------------------------------------------------------------------------
# Total Info
# ---------------------------------------------------------------------------

# TOTAL_ROWS 右邊那個名字對應的取值函式。
#
# 一個函式收一個 `info`（下面 _total_info 組的那包，裡面有 branch、sha、
# fw_version、total_seconds、gitlab、repo_path），回傳**已經可以直接放進
# 表格的 HTML**：該轉義的轉義、該包成連結的包好。回傳的東西不會再被轉義
# 一次，所以帶進來的原始字串一定要自己 _escape()。
#
# 要多一種值（例如機種名稱、log 份數）就在這裡多一個函式、在上面的 TOTAL_ROWS
# 多一列。值要從哪裡來是程式的事，所以這裡是函式；要顯示哪幾列、叫什麼名字
# 是版面的事，所以那是上面那張表。

# 一個值就直接寫，好幾個就列成 `2（a、b）`（和 MST Version 同一種寫法）。
MULTI_FORMAT = "{count}（{items}）"


def _multi(values, link_of=None):
    """一個值回那個值，好幾個回 `2（a、b）`。link_of 給的話每一個都包成連結。"""
    if not values:
        return ""
    items = [_link(value, link_of(value)) if link_of else _escape(value)
             for value in values]
    if len(items) == 1:
        return items[0]
    return MULTI_FORMAT.format(count=len(items), items=NAME_JOIN.join(items))


def _total_branch(info):
    gitlab = info["gitlab"]
    branches = _unique(entry["info"]["git_pattern"]["branch"]
                       for entry in info["logs"])
    return _multi(branches,
                  lambda value: gitlab.tree(info["repo_path"], value)
                  if gitlab else "")


def _total_sha(info):
    gitlab = info["gitlab"]
    shas = _unique(entry["info"]["git_pattern"]["sha"]
                   for entry in info["logs"])
    return _multi(shas,
                  lambda value: gitlab.commit(info["repo_path"], value)
                  if gitlab else "")


def _total_patterns(info):
    """這一批裡有哪幾隻 pattern，各自連到 Jira 的 Test Case。

    通常只有一隻（這份報告的用途就是「一隻 pattern 跑很多 FW」）；混了好
    幾隻時全部列出來，因為下面的分頁就是那幾隻。
    """
    names = _unique(entry["info"]["pattern"]["name"] for entry in info["logs"])
    if not names:
        return ""
    return NAME_JOIN.join(_link(name, info["links"].test_case(name))
                          for name in names)


def _total_fw_versions(info):
    """幾個 FW 版本，後面括號裡列出是哪幾個。

    只寫數字的話，讀報告的人還是得自己捲下去把表上的版本抄一遍 —— 而「這
    次比了哪幾版」正是這份報告最上面該講的話。
    """
    versions = _unique(_fw_version_of(entry) for entry in info["logs"])
    if not versions:
        return ""
    return _escape(FW_VERSIONS_FORMAT.format(
        count=len(versions), versions=NAME_JOIN.join(versions)))


def _total_passed(info):
    """`3/5(60%)`：判定為 PASS 的份數 / 總份數。"""
    logs = info["logs"]
    passed = sum(1 for entry in logs
                 if entry["info"]["log"]["result"] == PASSED_VERDICT)

    text = TOTAL_PASSED_FORMAT.format(passed=passed, total=len(logs),
                                      rate=_rate(passed, len(logs)))
    if info["only_failed"]:
        text += ONLY_FAILED_NOTE
    return _escape(text)


def _rate(passed, total):
    """百分比：一位小數，尾數的 0 去掉（62.5、50、0）。總數 0 時是 0。"""
    if not total:
        return "0"
    return "%g" % round(passed * 100.0 / total, 1)


def _unique(values):
    """去掉空值與重複，照自然順序排 —— EDFM10.3 排在 EDFM11.0 前面。"""
    return sorted(set(value for value in values if value), key=_natural_key)


def _total_execution_time(info):
    return _escape(_spell_duration(info["total_seconds"]))


TOTAL_VALUES = {
    "branch":         _total_branch,
    "sha":            _total_sha,
    "patterns":       _total_patterns,
    "fw_versions":    _total_fw_versions,
    "execution_time": _total_execution_time,
    "total_passed":   _total_passed,
}


def _total_info(logs, total_seconds, gitlab, repo_path,
                links, only_failed):
    # 標題是**產生這份報告的日期**，不是 log 的日期：同一批 log 整理兩次會是
    # 兩份報告，而讀報告的人要知道他看的是哪一次整理的。
    today = datetime.datetime.now().strftime("%Y%m%d")

    info = {
        "logs":          logs,
        "total_seconds": total_seconds,
        "gitlab":        gitlab,
        "repo_path":     repo_path,
        "links":         links,
        "only_failed":   only_failed,
    }

    out = ['<p dir="auto"><b style="font-size:24px; text-align:start">'
           '<a id="%s" name="%s"></a>%s</b></p>' % (today, today, today),
           '<table border="1" class="jeditorTable" '
           'style="width:100%; table-layout:fixed;"><tbody>']

    for label, source in TOTAL_ROWS:
        if source not in TOTAL_VALUES:
            raise ValueError(
                "Total Info 的「%s」要的值 %r 不存在，可以用的有：%s"
                % (label, source, "、".join(sorted(TOTAL_VALUES))))

        out.append(
            '<tr>'
            '<td dir="auto" style="background-color:%s; width:%s;">'
            '<b><span style="font-size:11pt;">%s</span></b></td>'
            '<td dir="auto" style="background-color:%s; width:%s;">'
            '<span style="font-size:11pt;">%s</span></td>'
            '</tr>'
            # 左欄（欄位名）粗體，右欄（值）不粗體 —— 整張表都粗的話，粗體
            # 就不再指出任何東西。值已經轉義過（可能是一段 <a>），不能再
            # 轉一次。
            % (TOTAL_LABEL_BG, TOTAL_LABEL_WIDTH, _escape(label),
               TOTAL_VALUE_BG, TOTAL_VALUE_WIDTH, TOTAL_VALUES[source](info)))

    out.append('</tbody></table>')
    return "".join(out)


# ---------------------------------------------------------------------------
# Tab Info
# ---------------------------------------------------------------------------

def _categories(logs):
    """依 pattern 名稱分組，回傳 {pattern: [entry, …]}。"""
    # **依 pattern 名稱分頁**（Normal 是依 category）：這份報告的一個分頁就
    # 是「這隻 pattern 在各個 FW 上的結果」，而 category 在這裡整批都一樣。
    #
    # 分頁與組內的列都照名稱排序 —— 順序若取決於哪一份 log 先被掃到，同一批
    # log 換個掃描順序就會換一個排法，而兩份報告擺在一起比的時候，那種差異
    # 看起來像是內容不同。組內照 FW 版本排，版本一樣的再照檔名，所以同一版
    # 跑兩次的兩列會排在一起。
    buckets = {}
    for entry in logs:
        buckets.setdefault(entry["info"]["pattern"]["name"], []).append(entry)

    groups = collections.OrderedDict()
    for name in sorted(buckets, key=_natural_key):
        groups[name] = sorted(
            buckets[name],
            key=lambda entry: (_natural_key(_fw_version_of(entry)),
                               _natural_key(entry["file"]["path"])))
    return groups


def _tab_info(groups, links):
    """分頁：隱藏的 radio + 當標籤用的 label + 每一個分頁一塊面板。

    radio 與 label 全部排在前面、面板排在後面：CSS 的 `~` 只看得到**後面**
    的兄弟節點，交錯擺的話選不到對應的面板。
    """
    out = ['<div class="tabs">']

    for index, category in enumerate(groups):
        out.append('<input type="radio" name="%s-tabs" id="%s-t%d"%s>'
                   % (REPORT_ID, REPORT_ID, index,
                      " checked" if index == 0 else ""))
        out.append('<label for="%s-t%d">%s</label>'
                   % (REPORT_ID, index, _escape(category or "(no pattern name)")))

    for index, (category, entries) in enumerate(groups.items()):
        out.append('<div class="panel p%d">' % index)
        out.append(_tab_table(entries, links))
        out.append('</div>')

    out.append('</div>')
    return "".join(out)


def _natural_key(name):
    """自然排序用的鍵：`E2T` 排在 `E10T` 之前，且不分大小寫。

    與左側 log 清單同一種排法。純字串排序會把 `E10T` 排到 `E2T` 前面，而
    使用者找分頁是照數字找的。
    """
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", name)]


def _tab_table(entries, links):
    out = ['<table border="1" class="jeditorTable" '
           'style="border-width: 1px 1px 1px 1px; width:100%;"><tbody>',
           '<tr>']

    for title, width, _align, _source in COLUMNS:
        out.append('<td dir="auto" style="background-color:%s; %s '
                   'text-align:center; width:%s;"><b>%s</b></td>'
                   % (HEADER_BG, CELL_BORDER, width, _escape(title)))
    out.append('</tr>')

    total = 0
    for number, entry in enumerate(entries, 1):
        seconds = _seconds_of(entry)
        total += seconds

        cell = {"number": number, "entry": entry, "seconds": seconds,
                "links": links}

        out.append('<tr>')
        for title, width, align, source in COLUMNS:
            if source not in COLUMN_VALUES:
                raise ValueError(
                    "「%s」那一欄要的值 %r 不存在，可以用的有：%s"
                    % (title, source, "、".join(sorted(COLUMN_VALUES))))

            # 資料格不粗體。表頭與最後一列的總計才粗 —— 那兩個是「要先看到
            # 的」，而每一格都粗等於沒有任何一格被指出來。
            out.append('<td dir="auto" style="background-color:%s; %s '
                       'text-align:%s; width:%s;">%s</td>'
                       % (DATA_BG, CELL_BORDER, align, width,
                          COLUMN_VALUES[source](cell)))
        out.append('</tr>')

    out.append(_total_row(total))
    out.append('</tbody></table>')
    return "".join(out)


def _total_row(total_seconds):
    """最後一列：只有 TOTAL_COLUMN 那一格有值，其餘留白。

    前兩欄合併成一格（colspan），與使用者提供的版型一致。合併後的寬度由前
    兩欄相加而來，不寫死 —— 寫死的話，改了 COLUMNS 的寬度而忘了改這裡，整
    張表的最後一列會自己歪掉。
    """
    merged = _percent(COLUMNS[0][1]) + _percent(COLUMNS[1][1])
    blank = ('<td colspan="2" dir="auto" rowspan="1" '
             'style="background-color:%s; border-color:%s; %s '
             'text-align:left; width:%g%%;">&nbsp;</td>'
             % (BLANK_BG, BLANK_BG, CELL_BORDER, merged))

    out = ['<tr>', blank]
    for index, (_title, width, _align, source) in enumerate(COLUMNS):
        if index < 2:
            continue        # 已經被上面那一格的 colspan 蓋掉
        body = ("<b>%s</b>" % _clock(total_seconds)
                if source == TOTAL_COLUMN else "&nbsp;")
        out.append('<td dir="auto" style="background-color:%s; '
                   'border-color:%s; %s text-align:left; width:%s;">%s</td>'
                   % (BLANK_BG, BLANK_BG, CELL_BORDER, width, body))
    out.append('</tr>')
    return "".join(out)


# --- 每一欄的取值 ----------------------------------------------------------
#
# 一個函式收一包 `cell`（number、entry、seconds、links），回傳**已經可以直接
# 放進表格的 HTML**：該轉義的轉義、該包成連結的包好。回傳的東西不會再被轉義
# 一次，所以帶進來的原始字串一定要自己 _escape()。

def _cell_number(cell):
    return _escape(str(cell["number"]))


def _cell_fw_version(cell):
    return _escape(_fw_version_of(cell["entry"]))


def _cell_pattern(cell):
    name = cell["entry"]["info"]["pattern"]["name"]
    return _link(name, cell["links"].test_case(name))


def _cell_pattern_version(cell):
    pattern = cell["entry"]["info"]["pattern"]
    return _link(pattern["version"],
                 cell["links"].version(pattern["name"], pattern["version"]))


def _cell_execution_time(cell):
    return _escape(_clock(cell["seconds"]))


def _cell_result(cell):
    return _result_cell(cell["entry"]["info"]["log"]["result"])


def _cell_comment(cell):
    return ""


COLUMN_VALUES = {
    "number":          _cell_number,
    "fw_version":      _cell_fw_version,
    "pattern":         _cell_pattern,
    "pattern_version": _cell_pattern_version,
    "execution_time":  _cell_execution_time,
    "result":          _cell_result,
    "comment":         _cell_comment,
}


def _percent(width):
    """把 `"22%"` 這種寬度變成數字。看不懂就當 0 —— 合併格會窄一點，但不會壞。"""
    try:
        return float(width.strip().rstrip("%"))
    except (AttributeError, ValueError):
        return 0.0


def _result_cell(result):
    """判定那一格。

    PASS / FAIL 用粗體 —— 整張表只有這一欄是人掃過去在找的東西，其餘的資料格
    都不粗體，粗的那幾格就是視線的落點。沒有判定時（總計那一列、或讀不出來）
    留細體，那是「沒有這個值」，不是一種判定。
    """
    color = RESULT_COLORS.get(result)
    if not color:
        return _escape(result or NO_RESULT)
    return '<b><span style="color:%s;">%s</span></b>' % (color, _escape(result))



# ---------------------------------------------------------------------------
# Jira 連結
# ---------------------------------------------------------------------------

class _JiraLinks(object):
    """把 pattern 名稱與版本換成 Jira 的網址。

    所有名稱**一次撈回來**（名稱多時分成幾句 JQL），之後兩種連結都從同一份
    結果裡挑。真的用到第一個連結時才送查詢 —— 沒設定 Jira、或這份報告根本
    沒有 pattern 名稱時，一句都不會送。
    """

    def __init__(self, jira, names):
        self._jira = jira
        # 去重 + 排序：同一個 pattern 在一批 log 裡出現好幾次是常態，而排序
        # 讓同一批 log 每次送出的 JQL 一字不差（查 Jira 的紀錄時對得起來）。
        self._names = sorted(set(name for name in names if name))
        self._issues = None             # None = 還沒查
        self._test_case = {}
        self._version = {}

    # --- 查詢 ---

    def _load(self):
        if self._issues is not None:
            return self._issues

        self._issues = []
        if self._jira is None or not self._names:
            return self._issues

        for start in range(0, len(self._names), JQL_BATCH_SIZE):
            batch = self._names[start:start + JQL_BATCH_SIZE]
            jql = JQL_JOIN.join(NAME_TERM_JQL.format(name=_jql(name))
                                for name in batch)
            self._issues.extend(self._jira.search(
                jql, fields=JIRA_FIELDS, max_items=JQL_MAX_ISSUES))

        return self._issues

    # --- 兩種連結 ---

    def test_case(self, name):
        """那個 pattern 的 Test Case 單，找不到回空字串。"""
        if not name or self._jira is None:
            return ""
        if name not in self._test_case:
            matched = [issue for issue in self._load()
                       if _issue_type_of(issue) == TEST_CASE_ISSUE_TYPE
                       and name in _summary_of(issue)]
            self._test_case[name] = self._browse(_newest(matched))
        return self._test_case[name]

    def version(self, name, version):
        """那一版的單，找不到回空字串。

        標題要長成 `<任意字串><Pattern Name> <版本號>`，後半段一字不差 ——
        `~` 是模糊比對，撈回來的那一堆裡 `v1.4.2` 與 `v1.4.20` 都在，連錯
        版本比沒有連結更糟。
        """
        if not name or not version or self._jira is None:
            return ""

        key = (name, version)
        if key not in self._version:
            wanted = VERSION_SUMMARY_FORMAT.format(name=name, version=version)
            matched = [issue for issue in self._load()
                       if _summary_of(issue).endswith(wanted)]
            self._version[key] = self._browse(_newest(matched))
        return self._version[key]

    def _browse(self, issue):
        return self._jira.browse(issue.get("key", "")) if issue else ""


def _issue_type_of(issue):
    return ((issue.get("fields") or {}).get("issuetype") or {}).get("name") or ""


def _jql(value):
    """把一個值放進 JQL 的雙引號裡。

    JQL 沒有可用的跳脫寫法，所以值裡的雙引號直接拿掉 —— 留著的話整句語法
    錯誤，而 Jira 回的錯誤訊息看不出跟 pattern 名稱有關。
    """
    return str(value or "").replace('"', "")


def _summary_of(issue):
    return (issue.get("fields") or {}).get("summary") or ""


def _newest(issues):
    """多筆時取建立日期最新的那一筆；沒有就回 None。

    時間字串形如 `2026-11-19T19:39:03.220+0800`，只看前 19 個字（到秒）——
    同一台 Jira 的時區一致，而毫秒與時區在「哪一張比較新」這件事上不影響
    結果。看不懂的字串排在最後，不讓它搶走第一名。
    """
    if not issues:
        return None

    def key(issue):
        created = (issue.get("fields") or {}).get("created") or ""
        return (created[:19], issue.get("key", ""))

    return sorted(issues, key=key, reverse=True)[0]


def _link(text, url):
    """`<a>` 包起來；沒有網址就只有轉義過的文字。"""
    if not url:
        return _escape(text)
    return '<a href="%s">%s</a>' % (_escape(url), _escape(text))


# ---------------------------------------------------------------------------
# 時間
# ---------------------------------------------------------------------------

_CLOCK_RE = re.compile(r"^\s*(\d+):(\d{1,2}):(\d{1,2})\s*$")


def _seconds_of(entry):
    """一份 log 的執行時間，單位秒。解析不出來算 0。

    算 0 而不是整份報告失敗：那一份的 Execution Time 欄位會顯示 0000:00:00，
    使用者看得到是哪一份沒有時間，而其餘十九份的報告照樣產得出來。
    """
    match = _CLOCK_RE.match(entry["info"]["log"]["execute_time"] or "")
    if not match:
        return 0
    hours, minutes, seconds = (int(part) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _clock(seconds):
    """`0000:05:58` —— 小時補到四位。

    四位而不是兩位：一輪跑上幾天的情況存在，而兩位數的 99 小時之後會變成
    三位，整欄的寬度跟著跳。
    """
    return "%04d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60,
                               seconds % 60)


def _spell_duration(seconds):
    """`2 Hours 27 Minutes 30 Seconds`。

    前面是 0 的單位省略（`27 Minutes 30 Seconds`、`30 Seconds`）—— 跑了半分鐘
    的那一次寫成「0 Hours 0 Minutes 30 Seconds」，要讀三個數字才知道是半分鐘。
    中間的 0 不省略：`2 Hours 0 Minutes 30 Seconds` 省掉中間那一段會變成
    「2 Hours 30 Seconds」，一眼看過去像是兩個半小時。
    """
    units = ((seconds // 3600, "Hours"),
             (seconds // 60 % 60, "Minutes"),
             (seconds % 60, "Seconds"))

    parts = []
    for value, label in units:
        if not parts and value == 0 and label != "Seconds":
            continue        # 還沒開始，而且不是最後一個單位
        parts.append("%d %s" % (value, label))
    return " ".join(parts)


def _escape(value):
    """HTML 轉義。

    log 裡的值是從別人的機器上讀出來的文字，不是我們寫的常數 —— 裡面出現
    `<` 的那一天，整張表會從那一格開始變成一團亂碼，而原因完全看不出來。
    """
    return (str(value or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))
