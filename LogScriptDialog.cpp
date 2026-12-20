#include "LogScriptDialog.h"

#include <QDialogButtonBox>
#include <QFile>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QListWidget>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QRegExp>
#include <QTextStream>
#include <QVBoxLayout>

namespace {

// 固定尺寸，與主視窗、其餘對話框一致 —— 尺寸會不會被拖動不該因視窗而異。
// 寬度 900 讓左邊的清單放得下帶子資料夾的路徑，右邊仍有一半在放說明。
const int kDialogWidth  = 900;
const int kDialogHeight = 520;

// 左欄寬度。固定而不是依內容伸縮：內容一換，兩欄的分界就會跳，而使用者在
// 兩次開啟之間記得的是「清單在左邊那一條」。
const int kListWidth = 380;

// 右邊那一欄顯示的說明，取自腳本裡的這個變數：
//
//     DESCRIPTION = """What this script does."""
//
// 用一個專門的變數而不是整段 docstring：docstring 是寫給改這支腳本的人看
// 的（規則、取捨、邊角案例，而且本專案一律用中文），這裡要的是給**使用者**
// 看的一句話。兩者混用的話，對話框右邊會變成一篇設計說明。
const char *kDescriptionName = "DESCRIPTION";

// 找不到那個變數時退而取開頭的 docstring —— 總比一片空白好。
const char *kTripleDouble = "\"\"\"";
const char *kTripleSingle = "\x27\x27\x27";

// 讀多少行就放棄。說明一定在檔案開頭那一帶。
const int kScanLines = 80;

} // namespace

LogScriptDialog::LogScriptDialog(const QList<QPair<QString, QString> > &scripts,
                                 const QString &logName,
                                 QWidget *parent)
    : QDialog(parent)
    , m_scripts(scripts)
    , m_list(new QListWidget(this))
    , m_description(new QPlainTextEdit(this))
    , m_execute(new QPushButton(QString("Execute"), this))
{
    setWindowTitle(QString("Execute Log Script － %1").arg(logName));

    // 標題列的 "?" 拿掉：那是 What's This 模式，本程式沒有任何元件提供說明
    // 文字，按了之後游標變成問號、點哪裡都沒反應。
    setWindowFlags(windowFlags() & ~Qt::WindowContextHelpButtonHint);
    setFixedSize(kDialogWidth, kDialogHeight);

    m_list->setFixedWidth(kListWidth);
    m_list->setEditTriggers(QAbstractItemView::NoEditTriggers);
    m_list->setSelectionMode(QAbstractItemView::SingleSelection);

    m_description->setReadOnly(true);
    m_description->setLineWrapMode(QPlainTextEdit::WidgetWidth);

    for (int i = 0; i < m_scripts.size(); ++i) {
        QListWidgetItem *const item =
                new QListWidgetItem(m_scripts.at(i).first, m_list);
        item->setToolTip(m_scripts.at(i).second);
    }

    QHBoxLayout *const columns = new QHBoxLayout;
    columns->addWidget(m_list);
    columns->addWidget(m_description);

    QDialogButtonBox *const buttons =
            new QDialogButtonBox(QDialogButtonBox::Cancel, this);
    connect(buttons, SIGNAL(rejected()), this, SLOT(reject()));

    // Execute 自己放在 button box 左邊而不是當成 AcceptRole：那個位置由平台
    // 樣式決定，而這個視窗要的是「跑下去」擺在最顯眼的地方。
    QHBoxLayout *const buttonRow = new QHBoxLayout;
    buttonRow->addWidget(m_execute, 1);
    buttonRow->addWidget(buttons);

    QVBoxLayout *const layout = new QVBoxLayout(this);
    layout->addLayout(columns);
    layout->addLayout(buttonRow);

    connect(m_list, SIGNAL(itemSelectionChanged()),
            this, SLOT(onSelectionChanged()));
    connect(m_execute, SIGNAL(clicked()), this, SLOT(accept()));

    // 預設選第一個。只有一支腳本時尤其明顯 —— 不選的話使用者得先點一下那
    // 唯一的項目，Execute 才會亮。
    if (m_list->count() > 0)
        m_list->setCurrentRow(0);
    else
        m_description->setPlainText(
                    QString("scripts/log_info/log_script/ 底下沒有任何 .py。"));

    onSelectionChanged();
}

QString LogScriptDialog::selectedPath() const
{
    const int row = m_list->currentRow();
    if (row < 0 || row >= m_scripts.size())
        return QString();
    return m_scripts.at(row).second;
}

void LogScriptDialog::onSelectionChanged()
{
    const QString path = selectedPath();

    m_execute->setEnabled(!path.isEmpty());
    if (path.isEmpty())
        return;

    m_description->setPlainText(describe(path));
}

QString LogScriptDialog::describe(const QString &path)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return QString("讀不到這一支：%1").arg(path);

    QTextStream in(&file);
    in.setCodec("UTF-8");

    QStringList lines;
    int scanned = 0;
    while (!in.atEnd() && scanned < kScanLines) {
        lines << in.readLine();
        ++scanned;
    }
    file.close();

    QString text = valueOf(lines, QString(kDescriptionName));
    if (text.isEmpty())
        text = firstDocstring(lines);

    return text.isEmpty()
            ? QString("這一支沒有寫 %1，右邊沒有東西可以顯示。\n\n%2")
              .arg(QString(kDescriptionName), path)
            : text;
}

QString LogScriptDialog::valueOf(const QStringList &lines, const QString &name)
{
    // 只認「等號後面直接接一段字串字面值」這一種寫法（單引號、雙引號、
    // 三引號都收，三引號可以跨行）。運算式與串接看不出值，與其猜一個不如
    // 退回 docstring。
    const QRegExp head(QString("^\\s*%1\\s*=\\s*(QUOTES)(.*)$").arg(name)
                       .replace(QString("QUOTES"),
                                QString("%1|%2|\"|\x27")
                                .arg(QString(kTripleDouble),
                                     QString(kTripleSingle))));

    for (int i = 0; i < lines.size(); ++i) {
        if (head.indexIn(lines.at(i)) < 0)
            continue;

        const QString quote = head.cap(1);
        const QString rest = head.cap(2);

        const int end = rest.indexOf(quote);
        if (end >= 0)
            return rest.left(end).trimmed();        // 同一行就收尾

        QStringList body;
        body << rest;
        for (int j = i + 1; j < lines.size(); ++j) {
            const int at = lines.at(j).indexOf(quote);
            if (at >= 0) {
                body << lines.at(j).left(at);
                return body.join(QString("\n")).trimmed();
            }
            body << lines.at(j);
        }
        return body.join(QString("\n")).trimmed();  // 沒收尾（檔案被截斷）
    }
    return QString();
}

QString LogScriptDialog::firstDocstring(const QStringList &lines)
{
    QString quote;
    QStringList body;

    for (int i = 0; i < lines.size(); ++i) {
        QString line = lines.at(i);

        if (quote.isEmpty()) {
            const int at = line.indexOf(QString(kTripleDouble)) >= 0
                    ? line.indexOf(QString(kTripleDouble))
                    : line.indexOf(QString(kTripleSingle));
            if (at < 0)
                continue;

            quote = line.mid(at, 3);
            line = line.mid(at + 3);

            const int end = line.indexOf(quote);
            if (end >= 0)
                return line.left(end).trimmed();
            body << line;
            continue;
        }

        const int end = line.indexOf(quote);
        if (end >= 0) {
            body << line.left(end);
            break;
        }
        body << line;
    }
    return body.join(QString("\n")).trimmed();
}
