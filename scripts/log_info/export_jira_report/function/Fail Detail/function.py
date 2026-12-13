"""Jira Report Function：Fail Detail。

一份 log 一列，但欄位換成「這一份是在哪裡掛的」：三個階段各自的判定，加上
失敗的那一段是哪一個。

和 Summary Table 的差別不只是欄位 —— 這一份**只列沒有通過的那幾份**，
Pass 的那幾份在這張表上沒有任何資訊量。所以工具上的「Only failed log」
是另一回事：那一個同時決定壓縮包裡要收哪幾份，這裡只影響表格。
"""

STAGES = (("Pre Process",  "pre"),
          ("Main Process", "main"),
          ("Post Process", "post"))

NOT_RUN  = "Not Run"
UNPARSED = "（無法解析）"


def build_report(inputs):
    document = inputs["export"]

    rows = [entry for entry in document["logs"]
            if not entry["parsed"] or entry["info"]["log"]["result"] != "PASS"]

    if not rows:
        # 一列都沒有的時候給一句話，而不是一張只有表頭的空表 —— 空表貼進
        # Jira，看的人分不出是「全部都過」還是「這個工具壞了」。
        return "<p>所有 log 都是 Pass（共 %d 份）。</p>" % document["log_count"]

    lines = ["<table>", "<tbody>", "<tr>",
             "<th>Log</th>", "<th>Result</th>"]
    for title, _ in STAGES:
        lines.append("<th>%s</th>" % title)
    lines.append("<th>Device</th><th>Version</th><th>Pattern</th></tr>")

    for entry in rows:
        info = entry["info"]
        lines.append("<tr>")
        lines.append("<td>%s</td>" % _escape(entry["file"]["path"]))

        if not entry["parsed"]:
            lines.append("<td>%s</td>" % UNPARSED)
            for _ in range(len(STAGES) + 3):
                lines.append("<td></td>")
            lines.append("</tr>")
            continue

        lines.append("<td>%s</td>" % _escape(info["log"]["result"]))
        for _, key in STAGES:
            # 階段判定為空的意思是「這一段根本沒跑到」（前一段掛了，或 log
            # 在這裡被截斷）。空白格說不出這件事，所以寫出來。
            lines.append("<td>%s</td>"
                         % _escape(info["stage"][key] or NOT_RUN))
        lines.append("<td>%s</td>" % _escape(info["device"]["name"]))
        lines.append("<td>%s-%s</td>" % (_escape(info["device"]["version"]),
                                         _escape(info["device"]["minor"])))
        lines.append("<td>%s</td>" % _escape(info["pattern"]["version"]))
        lines.append("</tr>")

    lines.append("</tbody>")
    lines.append("</table>")
    return "".join(lines)


def _escape(value):
    return (str(value or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;"))
