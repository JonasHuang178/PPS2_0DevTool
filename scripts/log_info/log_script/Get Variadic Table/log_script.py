#!/usr/bin/env python3
"""Log Script：Get Variadic Table。

把 log 的 main 區段裡的 Variadic Table 抓出來，每一張畫成一張 PNG。

    [  MSG  ] Variadic Table (Format 1) - Retry Summary   <- 標題行
    [  MSG  ] --------------------                        <- 上框線
    [  MSG  ] | No | name | sum |                         <- 表頭
    [  MSG  ] --------------------                        <- 中框線
    [  MSG  ] |  1 | John  |  10 |                        <- 資料列
    [  MSG  ] |  2 | terry |  20 |
    [  MSG  ] --------------------                        <- 下框線

檔名 `VariadicTable_<標題>.png`，和那份 log 放在同一個資料夾；標題裡的空白
換成底線。同一個標題出現好幾次時，第二張之後加序號。

**切到哪裡為止**：從標題那一行往下，只要還是分隔線或 `|` 開頭的列就繼續，
**最後一條分隔線**就是結尾。不數「第幾條分隔線」—— 哪天表頭變兩列、或空表
少一條線，數數量的版本就會從那裡斷掉，而斷掉的結果看起來是一張正常的小表。

要畫圖需要 Pillow（`pip install pillow`）。沒裝不會在匯入時爆掉，而是在真的
要畫的時候回一則說得清楚的錯誤。
"""

import os
import re
import sys


# ===========================================================================
# 要改行為，改這一段
# ===========================================================================

# 標題行。`Table` 與（舊 log 裡的）`Tabvle` 都認，大小寫不計。
TABLE_RE = re.compile(
    r"Variadic\s+Tab(?:le|vle)\s*\(\s*Format\s*(?P<format>\d+)\s*\)"
    r"\s*-\s*(?P<title>.+?)\s*$",
    re.IGNORECASE)

# 要處理哪幾張表。空字串 = 全部；多張用逗號隔開（大小寫不計、前後空白不計）。
#
# 畫面上之後會有地方可以輸入，到時候那個值會蓋過這一行 —— 所以這裡填的是
# 「沒有人特別指定時要做什麼」。
TITLE_FILTER = ""

# 分隔線：訊息整段只有 `-`（三個以上）。長度隨內容變，所以不比對長度。
SEPARATOR_RE = re.compile(r"^-{3,}$")

# 資料列：以 `|` 開頭。結尾的 `|` 可有可無 —— 有些工具最後一欄後面不補。
ROW_PREFIX = "|"

# 表格中間容許夾幾行不相干的訊息（多執行緒的 log 會插隊）。
#
# 預設 0：格式本來就以分隔線結尾，所以「遇到不相干的行就收尾」剛好停在對的
# 地方。真的會插隊就調成 2、3；不管調多少，跳過了幾行都會寫在結果裡。
NOISE_TOLERANCE = 0

# 檔名。{title} 會換成標題（空白換成 SPACE_REPLACEMENT，檔名不能用的字元換成
# SAFE_REPLACEMENT）；同名的第二張之後會在副檔名前加 `_2`、`_3`。
OUTPUT_NAME       = "VariadicTable_{title}.png"
SPACE_REPLACEMENT = "_"
SAFE_REPLACEMENT  = "-"

# 哪一種 format 用哪一支解析。沒登記到的 format **跳過**並在結果裡說明 ——
# 拿 Format 1 的規則去硬解，解出來的是一張看起來正常、實際上錯的表。
#
# 要支援新的格式：寫一支 parse_xxx(lines)，在這裡多一行。
def FORMATS():
    return {1: parse_pipe_table}


# --- 畫圖 -------------------------------------------------------------------

# 字型。依序找，找到哪個用哪個；全部找不到就用 Pillow 內建的點陣字（很小，
# 但不會失敗）。
#
# **要兩個平台畫出一模一樣的圖，就放一個字型檔在這個資料夾裡**（清單第一個
# 就是它）—— 系統字型在 Windows 與 Linux 上不是同一套，字寬不同，圖的尺寸
# 就不同。Consolas 是微軟的字型，不能跟著專案散佈，所以要自備的話挑一個授權
# 允許散佈的（例如 DejaVu Sans Mono）。
FONT_CANDIDATES = (
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "DejaVuSansMono.ttf"),              # 自備（最優先）
    r"C:\Windows\Fonts\consola.ttf",                  # Windows
    r"C:\Windows\Fonts\cour.ttf",                     # Windows（退路）
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",      # Linux
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
)

FONT_SIZE    = 16
CELL_PADDING = 10          # 每一格文字左右（與上下）留白
LINE_WIDTH   = 1

TITLE_FONT_SIZE = 18
TITLE_PADDING   = 8

BACKGROUND  = (255, 255, 255)
GRID_COLOR  = (150, 150, 150)
TEXT_COLOR  = (0, 0, 0)
HEADER_BG   = (241, 196, 13)      # 和 Jira 報告的表頭同一個黃
TITLE_COLOR = (0, 0, 0)


# ===========================================================================


def run(inputs):
    log_path = inputs["log_path"]

    # 畫面上之後會傳進來的那個值優先；現在還沒有，所以多半是 TITLE_FILTER。
    wanted = _wanted_titles(inputs.get("argument") or TITLE_FILTER)

    lines = _main_lines(log_path)
    if lines is None:
        return "這份 log 沒有 main 區段，裡面不會有 Variadic Table。"

    tables = _find_tables(lines)
    if not tables:
        return "main 區段裡找不到 Variadic Table。"

    out = []
    used = {}
    made = 0

    for table in tables:
        label = "Format %d「%s」" % (table["format"], table["title"])

        if wanted and table["title"].strip().lower() not in wanted:
            out.append("%s：跳過（不在指定的標題裡）" % label)
            continue

        parse = FORMATS().get(table["format"])
        if parse is None:
            out.append("%s：跳過，沒有這個 format 的解析規則" % label)
            continue

        rows, header = parse(table)
        if not rows and not header:
            out.append("%s：跳過，表格裡沒有任何一列" % label)
            continue

        path = _output_path(log_path, table["title"], used)
        try:
            _draw(path, table["title"], header, rows)
        except RuntimeError as exc:
            return str(exc)     # 缺 Pillow 之類，整支停下來比畫一半有用

        made += 1
        note = []
        if table["skipped"]:
            note.append("跳過 %d 行雜訊" % table["skipped"])
        if not table["closed"]:
            note.append("沒有收尾的分隔線，表格可能不完整")

        out.append("%s：%d 列 -> %s%s"
                   % (label, len(rows), os.path.basename(path),
                      ("（%s）" % "、".join(note)) if note else ""))

    out.append("")
    out.append("共 %d 張，輸出在：%s" % (made, os.path.dirname(log_path)))
    return "\n".join(out)


# --- 找表格 -----------------------------------------------------------------

def _main_lines(log_path):
    """main 區段的每一行（已經去掉 timestamp 與 level 的訊息部分）。"""
    from script_utils import pps_log_utils

    section = pps_log_utils.parse_file(log_path, include_lines=True) \
              ["sections"].get("main") or {}
    if not section.get("present"):
        return None

    return [_message_of(line) for line in (section.get("text") or [])]


def _message_of(line):
    """把 `[時間][ MSG ] 內容` 的前綴去掉，只留內容。

    自己做而不是用 parser 的私有函式：那一支是給解析規則用的，不保證對外。
    規則一樣 —— 最後一個 `]` 之後就是訊息。
    """
    end = line.rfind("]")
    return (line[end + 1:] if end >= 0 else line).strip()


def _find_tables(lines):
    """掃出每一張表，回傳 [{format, title, lines, skipped, closed}, …]。"""
    tables = []
    index = 0

    while index < len(lines):
        hit = TABLE_RE.search(lines[index])
        if not hit:
            index += 1
            continue

        table = {
            "format":  int(hit.group("format")),
            "title":   hit.group("title").strip(),
            "lines":   [],
            "skipped": 0,
            "closed":  False,
        }

        index += 1
        noise = 0

        while index < len(lines):
            text = lines[index]

            if SEPARATOR_RE.match(text) or text.startswith(ROW_PREFIX):
                table["lines"].append(text)
                noise = 0
                index += 1
                continue

            # 不相干的行。容忍額度用完就收尾 —— 不相干的行不會進 lines，
            # 所以收尾時不必再回頭修剪。
            noise += 1
            if noise > NOISE_TOLERANCE:
                break
            table["skipped"] += 1
            index += 1

        # 格式以分隔線結尾。最後一行不是分隔線，表示 log 在這張表中間就斷了
        # —— 內容照樣留著（使用者最想看的那一張，往往剛好是最後、最容易不
        # 完整的那一張），只是標記起來。
        table["closed"] = bool(table["lines"]) and \
            bool(SEPARATOR_RE.match(table["lines"][-1]))

        tables.append(table)

    return tables


# --- Format 1 ---------------------------------------------------------------

def parse_pipe_table(table):
    """`| a | b |` 的表格，回傳 (資料列, 表頭列)。

    兩個都是**列的清單**（每一列是儲存格的清單）。表頭做成清單而不是單一
    列：有些表的表頭佔兩行（單位寫在第二行），只收一行的話第二行會掉到資料
    裡。

    分隔線把內容切成幾組，**第一組是表頭，其餘都是資料** —— 這個格式的表頭
    一定會印（上框線與中框線中間那一段）。只有表頭、沒有資料列的空表也因此
    畫得出來，而不是把表頭誤當成唯一的一列資料。
    """
    groups = [[]]
    for text in table["lines"]:
        if SEPARATOR_RE.match(text):
            if groups[-1]:
                groups.append([])
            continue
        groups[-1].append(_cells(text))

    groups = [group for group in groups if group]
    if not groups:
        return [], []

    return [row for group in groups[1:] for row in group], groups[0]


def _cells(text):
    """把 `|  1 | John |` 切成 ['1', 'John']。"""
    parts = text.split("|")

    # 頭尾的 `|` 會切出空字串，去掉；中間的空格是對齊用的，也去掉。
    if parts and not parts[0].strip():
        parts = parts[1:]
    if parts and not parts[-1].strip():
        parts = parts[:-1]
    return [part.strip() for part in parts]


# --- 畫圖 -------------------------------------------------------------------

def _font(size):
    from PIL import ImageFont

    for path in FONT_CANDIDATES:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue        # 檔案在但讀不了（壞檔、不是 TTF）就試下一個

    return ImageFont.load_default()


def _draw(path, title, header, rows):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise RuntimeError(
            "要畫 PNG 需要 Pillow，但它沒有裝。請在工具用的那個 Python 裡執行："
            "python -m pip install pillow")

    font = _font(FONT_SIZE)
    title_font = _font(TITLE_FONT_SIZE)

    table = list(header) + list(rows)
    columns = max(len(row) for row in table)

    # 每一格補齊成一樣的欄數 —— 少一格的那一列會讓後面的格子整排錯位。
    table = [row + [""] * (columns - len(row)) for row in table]

    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    widths = []
    for column in range(columns):
        widest = max(scratch.textlength(row[column], font=font)
                     for row in table)
        widths.append(int(widest) + CELL_PADDING * 2)

    row_height = FONT_SIZE + CELL_PADDING * 2
    title_height = (TITLE_FONT_SIZE + TITLE_PADDING * 2) if title else 0

    width  = sum(widths) + LINE_WIDTH
    height = title_height + row_height * len(table) + LINE_WIDTH

    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    if title:
        draw.text((CELL_PADDING, TITLE_PADDING), title,
                  font=title_font, fill=TITLE_COLOR)

    top = title_height
    for index, row in enumerate(table):
        if index < len(header):
            draw.rectangle([0, top, width - 1, top + row_height],
                           fill=HEADER_BG)

        left = 0
        for column, text in enumerate(row):
            draw.rectangle([left, top, left + widths[column], top + row_height],
                           outline=GRID_COLOR, width=LINE_WIDTH)
            draw.text((left + CELL_PADDING, top + CELL_PADDING), text,
                      font=font, fill=TEXT_COLOR)
            left += widths[column]

        top += row_height

    image.save(path)


# --- 檔名 -------------------------------------------------------------------

def _wanted_titles(raw):
    """把 "a, b" 變成 {"a", "b"}；空的回空集合（= 全部都要）。"""
    return set(part.strip().lower() for part in (raw or "").split(",")
               if part.strip())


def _safe(title):
    """標題變成檔名：空白換底線，檔名不能用的字元換掉。"""
    name = title.replace(" ", SPACE_REPLACEMENT)
    return re.sub(r'[\\/:*?"<>|]', SAFE_REPLACEMENT, name).strip(". ")


def _output_path(log_path, title, used):
    """輸出路徑。同一個標題第二張之後加序號，不覆蓋前一張。"""
    name = _safe(title) or "untitled"
    used[name] = used.get(name, 0) + 1

    filename = OUTPUT_NAME.format(title=name)
    if used[name] > 1:
        stem, ext = os.path.splitext(filename)
        filename = "%s_%d%s" % (stem, used[name], ext)

    return os.path.join(os.path.dirname(os.path.abspath(log_path)), filename)
