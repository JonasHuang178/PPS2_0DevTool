#include "JiraReportDialog.h"

#include <QCheckBox>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QListWidget>
#include <QPushButton>
#include <QTextEdit>
#include <QVBoxLayout>

namespace {

// 對話框的固定尺寸。
//
// 固定而不是可拖動，與主視窗、ProcessingDialog 一致 —— 尺寸會不會被拖動
// 不該因視窗而異。寬度 1000 是為了讓右邊的預覽區放得下一整行報告內容而
// 不換行；高度 440 容得下左欄十幾列加上底下的選項與按鈕。
const int kDialogWidth  = 1000;
const int kDialogHeight = 440;

// 左欄清單的寬度。固定寬度而不是依內容伸縮：內容一換，兩欄的分界就會跳，
// 而使用者在兩次開啟之間記得的是「清單在左邊那一條」。
const int kListWidth = 175;

} // namespace

JiraReportDialog::JiraReportDialog(QWidget *parent)
    : QDialog(parent)
    , m_itemList(new QListWidget(this))
    , m_preview(new QTextEdit(this))
    , m_saveAsSevenZip(new QCheckBox(QString("Save as .7z"), this))
    , m_onlyFailedLog(new QCheckBox(QString("Only failed log"), this))
    , m_exportButton(new QPushButton(QString("Export"), this))
{
    setWindowTitle(QString("Export Jira Report"));

    // 標題列的 "?" 拿掉。那是 Qt 給對話框的預設按鈕，按下去會進入 What's
    // This 模式而本程式沒有任何元件提供說明文字 —— 按了之後游標變成問號、
    // 點哪裡都沒反應，使用者只會覺得程式怪怪的。
    setWindowFlags(windowFlags() & ~Qt::WindowContextHelpButtonHint);

    setFixedSize(kDialogWidth, kDialogHeight);

    m_itemList->setFixedWidth(kListWidth);
    m_itemList->setEditTriggers(QAbstractItemView::NoEditTriggers);

    // 預覽是結果不是草稿，所以唯讀。
    m_preview->setReadOnly(true);

    // 預設值照使用者給的版面：壓縮打勾、只收失敗的 log 不打勾。
    m_saveAsSevenZip->setChecked(true);
    m_onlyFailedLog->setChecked(false);

    // 需求未定案，還沒有要呼叫的腳本。
    m_exportButton->setEnabled(false);

    QGroupBox *const arguments = new QGroupBox(QString("Export Argument"), this);
    QVBoxLayout *const argumentLayout = new QVBoxLayout(arguments);
    argumentLayout->addWidget(m_saveAsSevenZip);
    argumentLayout->addWidget(m_onlyFailedLog);

    QVBoxLayout *const rightLayout = new QVBoxLayout;
    rightLayout->addWidget(m_preview);
    rightLayout->addWidget(arguments);
    rightLayout->addWidget(m_exportButton);

    QHBoxLayout *const mainLayout = new QHBoxLayout(this);
    mainLayout->addWidget(m_itemList);
    mainLayout->addLayout(rightLayout);
}
