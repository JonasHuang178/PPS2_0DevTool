#ifndef JIRAREPORTDIALOG_H
#define JIRAREPORTDIALOG_H

#include "PythonRunner.h"

#include <QDialog>
#include <QPixmap>
#include <QString>
#include <QStringList>

QT_BEGIN_NAMESPACE
class QCheckBox;
class QLabel;
class QLineEdit;
class QListWidget;
class QPushButton;
class QScrollArea;
QT_END_NAMESPACE

class PPS2_0DevTool;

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
// 左欄是 **Jira Report Function**：scripts/log_info/export_jira_report/
// function/ 底下一個資料夾一個報告樣式。掃資料夾在 Qt 這一側（那是「畫面上
// 要列出什麼」），產生報告在 Python 那一側（那是業務邏輯）。
class JiraReportDialog : public QDialog
{
    Q_OBJECT

public:
    // logPaths 是清單上全部的 log，順序與畫面相同。對話框開啟的當下就定下來
    // —— 開著的時候背後的清單不會變（主視窗被這個強制回應的對話框擋住）。
    explicit JiraReportDialog(PPS2_0DevTool *shell, const QStringList &logPaths,
                              QWidget *parent = Q_NULLPTR);

protected:
    // 第一次顯示時才知道右欄真正多寬 —— 建構的當下版面還沒跑過，
    // viewport() 的寬度是一個還沒意義的小數字，拿它去縮圖會縮成指甲大小。
    void showEvent(QShowEvent *event) Q_DECL_OVERRIDE;

private slots:
    // 左欄選到的樣式換了：換右邊那張示意圖，並重算 Export 能不能按。
    void onFunctionChanged();

    // 按下 Export。勾了 .7z 時先跑規劃腳本（算建議檔名、檢查機種版本一致），
    // 再跳存檔對話框，最後才真的開工。
    void onExportClicked();

private:
    // 掃 function/ 底下的資料夾填進左欄。底線開頭的（_template）跳過。
    void loadFunctions();

    // 依設定檔裡的 7z 路徑決定 Save as .7z 能不能勾。沒設定或檔案不在就停用
    // 並在 tooltip 說明原因 —— 勾得起來卻一定失敗，是把問題推到最後一步才爆。
    void updateSevenZipState();

    // 依現在選到的樣式決定 Export 能不能按。
    void updateExportState();

    // 目前選到的樣式資料夾完整路徑；沒選或那一個不完整時回空字串。
    QString selectedFunctionDir() const;
    QString selectedFunctionName() const;

    // 右欄示意圖。沒有 demo.png 時顯示一行說明，而不是留一塊空白。
    void showDemoImage(const QString &functionDir);

    // 樣式自己要的那一格輸入。標籤放在樣式資料夾的 input.txt，**有那個檔案
    // 才顯示那一格** —— 不需要額外輸入的樣式不該在畫面上留一格空白讓人猜要
    // 填什麼。
    void showFunctionArgument(const QString &functionDir);

    // 樣式 export_jira_report.py 裡的 ARGUMENT_DEFAULT，沒寫或讀不出來回空字串。
    static QString argumentDefault(const QString &functionDir);

    // 把原圖依現在的面板寬度縮好放上去。載入與顯示各呼叫一次。
    void applyDemoScaling();

    // 真正開工。archivePath 為空代表不打包。
    void runExport(const QString &archivePath);

    // 腳本失敗時給使用者看的原因。
    static QString failureReason(const PythonRunner::PythonRunnerResult &result);

    PPS2_0DevTool *m_shell;
    QStringList    m_logPaths;

    // 設定檔裡的 7z 執行檔路徑。空字串 = 沒設定。
    QString m_sevenZipPath;

    // 左欄：一個項目一個 Jira Report Function。
    QListWidget *m_functionList;

    // 右上：示意圖。放在捲動區裡 —— 圖比面板寬的時候要能捲，縮放到看不清楚
    // 等於這張圖沒有用（它存在的理由就是讓人看圖選樣式）。
    QScrollArea *m_demoArea;
    QLabel      *m_demoLabel;

    // 原圖。縮放一律從它算起 —— 拿上一次縮過的結果再縮一次，連續切換幾個
    // 樣式之後圖會越來越糊，而每一次單看都說不出哪裡不對。
    QPixmap m_demoPixmap;

    // 樣式要的那一格：標籤與輸入格，住在 Export Argument 裡。沒有 input.txt
    // 的樣式整塊隱藏（m_argumentBox 是裝它們的容器）。
    QWidget   *m_argumentBox;
    QLabel    *m_argumentLabel;
    QLineEdit *m_argumentEdit;

    // 上一次選到的樣式名稱。換樣式時要先把輸入收進 s_arguments 再換內容，
    // 而 itemSelectionChanged 發出來的時候 currentItem() 已經是新的那一個了。
    QString m_currentFunction;

    // Export Argument 的兩個選項。
    QCheckBox *m_saveAsSevenZip;
    QCheckBox *m_onlyFailedLog;

    QPushButton *m_exportButton;
};

#endif // JIRAREPORTDIALOG_H
