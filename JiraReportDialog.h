#ifndef JIRAREPORTDIALOG_H
#define JIRAREPORTDIALOG_H

#include <QDialog>

QT_BEGIN_NAMESPACE
class QCheckBox;
class QListWidget;
class QPushButton;
class QTextEdit;
QT_END_NAMESPACE

// Export Jira Report 的對話框。
//
// 屬於 Log Info 功能（由它的 Export Jira Report 鈕開啟），但自成一個類別而
// 不是塞進 LogInfo：那個類別已經在管清單、解析、欄位與匯出，再加一整個視窗
// 的版面會讓「哪一段在管哪一塊畫面」變得要讀完整個檔案才知道。
//
// 以程式碼組版面而不是再加一個 .ui：本專案只有主視窗用 .ui，對話框（見
// ProcessingDialog）一律在程式碼裡組。兩種做法混用的話，找某個元件在哪裡
// 設定時得先猜它屬於哪一派。
//
// ⚠ 目前**只有版面，沒有功能**：清單是空的、預覽區是空的、Export 鈕停用。
//   報告要包含什麼、兩個選項各自代表什麼行為，需求都還沒定案。版面先立起來
//   是為了討論時有東西可以指著講。
class JiraReportDialog : public QDialog
{
    Q_OBJECT

public:
    explicit JiraReportDialog(QWidget *parent = Q_NULLPTR);

private:
    // 左欄：報告要涵蓋的項目。內容來源尚未定案。
    QListWidget *m_itemList;

    // 右上：預覽區。唯讀 —— 這裡顯示的是產生出來的結果，不是給人編輯的草稿。
    QTextEdit *m_preview;

    // Export Argument 的兩個選項。
    QCheckBox *m_saveAsSevenZip;
    QCheckBox *m_onlyFailedLog;

    // 右下：Export。停用中 —— 可按卻什麼都不發生的按鈕比停用的按鈕難查，
    // 使用者會以為是匯出失敗，而不是「這一版還沒做」。
    QPushButton *m_exportButton;
};

#endif // JIRAREPORTDIALOG_H
