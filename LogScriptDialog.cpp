#include "LogScriptDialog.h"

#include <QDialogButtonBox>
#include <QFile>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QListWidget>
#include <QPlainTextEdit>
#include <QPushButton>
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

// docstring 的界線。只認最前面那一段 —— 腳本後面的函式各有各的 docstring，
// 收進來的話右邊會變成整份原始碼。
const char *kTripleDouble = "\"\"\"";
const char *kTripleSingle = "'''";

// 讀多少行就放棄找 docstring。開頭的註解與 import 不會有那麼長。
const int kScanLines = 60;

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
    in.setCodec("UTF-8");       // 說明多半是中文

    QString quote;
    QStringList body;
    int scanned = 0;

    while (!in.atEnd() && scanned < kScanLines) {
        QString line = in.readLine();
        ++scanned;

        if (quote.isEmpty()) {
            // 還沒進到 docstring：找開頭那一段的起點。
            const int at = line.indexOf(QString(kTripleDouble)) >= 0
                    ? line.indexOf(QString(kTripleDouble))
                    : line.indexOf(QString(kTripleSingle));
            if (at < 0)
                continue;

            quote = line.mid(at, 3);
            line = line.mid(at + 3);

            // 單行的 docstring（開頭與結尾在同一行）。
            const int end = line.indexOf(quote);
            if (end >= 0) {
                body << line.left(end);
                break;
            }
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
    file.close();

    const QString text = body.join(QString("\n")).trimmed();
    return text.isEmpty()
            ? QString("這一支沒有寫說明（開頭的 docstring）。\n\n%1").arg(path)
            : text;
}
