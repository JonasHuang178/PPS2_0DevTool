#ifndef LOGINFO_H
#define LOGINFO_H

#include "PythonRunner.h"
#include "ReportDialog.h"

#include <QList>
#include <QPair>
#include <QPoint>
#include <QModelIndex>
#include <QHash>
#include <QStringList>
#include <QObject>
#include <QString>

QT_BEGIN_NAMESPACE
class QStandardItemModel;
class QCheckBox;
class QLabel;
class QLineEdit;
class QListView;
class QPushButton;
class QTabWidget;
QT_END_NAMESPACE

class PPS2_0DevTool;

// 功能要用到的元件。由外殼在 UI_SetupSignal() 填好後交過來。
//
// 不直接傳整包 Ui::PPS2_0DevTool：功能之間互相獨立是本工具的基本原則，
// 讓一個功能看得到所有其他功能的元件是不必要的耦合。
struct LogInfoWidgets
{
    // Source
    QListView   *sourceView;
    QLineEdit   *filterEdit;
    QPushButton *filterClearButton;
    QCheckBox   *onlyFailedCheck;
    QLabel      *sourceCountLabel;
    QPushButton *exportJsonButton;
    QPushButton *exportJiraReportButton;
    QPushButton *exportConfluenceReportButton;

    // Pattern Info
    QLineEdit *patternAuthorEdit;
    QLineEdit *patternVersionEdit;

    // Log Info
    QLineEdit *logExecuteTimeEdit;
    QLineEdit *logResultEdit;

    // Device Info
    QLineEdit *deviceNameEdit;
    QLineEdit *deviceCapacityEdit;
    QLineEdit *deviceVersionEdit;
    QLineEdit *deviceMinorEdit;
    QLineEdit *deviceModelNumberEdit;
    QLineEdit *deviceSerialNumberEdit;
    QLineEdit *deviceChipIdEdit;

    // Git Info（三個分頁共用同一組欄位名稱）
    QTabWidget *gitTabWidget;
    QLineEdit  *gitPatternCategoryEdit;
    QLineEdit  *gitPatternBranchEdit;
    QLineEdit  *gitPatternShaEdit;

    LogInfoWidgets()
        : sourceView(Q_NULLPTR)
        , filterEdit(Q_NULLPTR)
        , filterClearButton(Q_NULLPTR)
        , onlyFailedCheck(Q_NULLPTR)
        , sourceCountLabel(Q_NULLPTR)
        , exportJsonButton(Q_NULLPTR)
        , exportJiraReportButton(Q_NULLPTR)
        , exportConfluenceReportButton(Q_NULLPTR)
        , patternAuthorEdit(Q_NULLPTR)
        , patternVersionEdit(Q_NULLPTR)
        , logExecuteTimeEdit(Q_NULLPTR)
        , logResultEdit(Q_NULLPTR)
        , deviceNameEdit(Q_NULLPTR)
        , deviceCapacityEdit(Q_NULLPTR)
        , deviceVersionEdit(Q_NULLPTR)
        , deviceMinorEdit(Q_NULLPTR)
        , deviceModelNumberEdit(Q_NULLPTR)
        , deviceSerialNumberEdit(Q_NULLPTR)
        , deviceChipIdEdit(Q_NULLPTR)
        , gitTabWidget(Q_NULLPTR)
        , gitPatternCategoryEdit(Q_NULLPTR)
        , gitPatternBranchEdit(Q_NULLPTR)
        , gitPatternShaEdit(Q_NULLPTR) {}
};

// Log Info 功能。
//
// Qt 端只負責讓使用者選擇：解析 log、取出各區塊的欄位全部在 Python。
//
// 目前只有版面 —— 功能需求尚未定案，因此這個類別還沒有任何腳本呼叫。
// 需求確定後，實作循既有兩個功能的形狀：單步用 runFunctionScript()，
// 多步用 runFunctionFlow()，而且**只在收到 PASS 之後才一次套用到畫面**。
class LogInfo : public QObject
{
    Q_OBJECT

public:
    // 功能名稱。同時是 tab 標題與設定檔 Function 底下的鍵名。
    static QString functionName();

    explicit LogInfo(PPS2_0DevTool *shell, QObject *parent = Q_NULLPTR);

    // 接上元件並建立訊號連接。外殼在 UI_SetupSignal() 呼叫一次。
    void attachWidgets(const LogInfoWidgets &widgets);

    // 進入功能（切換到本分頁，或啟動時本分頁即為當前分頁）。
    void enterFunction();

public slots:
    void onSourcePathChanged(const QString &sourceFilePath,
                             const QString &functionName);

private slots:
    void onFilterTextChanged(const QString &text);
    void onFilterClearClicked();
    // 清單上選到的那一筆換了。解析那一份 log 並把結果填進右側欄位。
    void onSourceCurrentChanged(const QModelIndex &current,
                                const QModelIndex &previous);

    // 按下 Export JSON：問使用者存到哪裡，再把**清單上全部的** log 匯出
    // 成一份 JSON。匯出的是整份清單而不是選取的那一筆 —— 選取決定的是右側
    // 顯示哪一份，與匯出是兩件事。
    void onExportJsonClicked();

    // 按下 Export Jira Report / Export Confluence Report：開啟報告對話框，
    // 把清單上全部的 log 交給它。兩顆鈕開的是同一個對話框，只是目的地不同。
    void onExportJiraReportClicked();
    void onExportConfluenceReportClicked();

    // 在清單上按右鍵：對**點到的那一筆** log 開一個選單。
    void onSourceContextMenu(const QPoint &pos);

private:
    // 兩顆 Export … Report 鈕共用的那一段：開一個報告對話框。
    void openReportDialog(const ReportDialog::Kind &kind);

    // 右鍵選單的三個動作。logPath 是點到的那一筆。
    //
    // 三個都只是「問一句，然後跑一支腳本」—— 要改它們做什麼（模板、欄位、
    // 要不要附檔），改腳本就好，Qt 這一側不必重編。
    void createJiraFromLogs(const QStringList &logPaths);
    QString describeTargets(const QStringList &logPaths) const;
    void showCreatedIssues(const QStringList &ordered,
                           const PythonRunner::PythonRunnerResult &result);
    void markIssueKeys();
    void updateJiraWithLog(const QString &logPath);
    void runLogScript(const QStringList &logPaths,
                      const QString &scriptPath);

    // scripts/log_info/log_script/ 底下的那幾支 .py（顯示名稱 → 完整路徑）。
    // 顯示名稱含子資料夾，例如 `VUC_Validation/parsing_ICV.py`。
    static QList<QPair<QString, QString> > logScripts();
    static void collectLogScripts(const QString &dir, const QString &prefix,
                                  int depth,
                                  QList<QPair<QString, QString> > *found);

    // 設定檔有沒有 Jira 可用。沒有的話，選單上與 Jira 有關的那幾項停用並在
    // tooltip 說明原因 —— 可按卻一定失敗，是把問題推到最後一步才爆。
    QString jiraUnavailableReason() const;

    // 清單中的一筆。顯示 name，保存 path ——
    // 完整路徑前綴完全相同又很長，顯示出來只會撐爆清單寬度。
    struct FileEntry
    {
        QString name;
        QString path;

        // 這一輪失敗了（由腳本依檔名判定）。清單上那一列會是紅色粗體 ——
        // 使用者打開這個分頁最常見的目的就是「哪幾份掛了」。
        bool failed;

        FileEntry() : failed(false) {}
    };

    // 解析選到的那一份 log。路徑為空時只清空欄位，不呼叫腳本。
    void parseLog(const QString &logPath);

    // 把解析結果填進右側欄位。只在收到 PASS 之後呼叫一次。
    void applyInfo(const QJsonObject &info);

    // 重新掃描來源路徑該層的 .log，結果換掉清單的內容。
    // 來源路徑為空時不呼叫腳本，直接清空 —— 那會是一次注定失敗的呼叫。
    void reloadSource();
    void setSourceEntries(const QList<FileEntry> &entries);
    static QList<FileEntry> parseFiles(const QJsonObject &data);

    // 清單上全部的 log 路徑，順序與畫面相同。
    /// 畫面上**看得到**的那幾份（過濾之後）。匯出吃的就是這一份。
    QStringList logPaths() const;

    /// 勾起來的那幾份（Execute Log Script 要跑的）。沒有勾就是空的。
    QStringList checkedLogPaths() const;
    void setAllChecked(bool checked);

    /// 依「只顯示 FAIL」把列藏起來或放出來，順便更新份數那一行。
    void applySourceFilter();

    // 依現在的清單決定匯出鈕能不能按。清單空的時候按下去只會得到一個錯誤
    // 訊息框，而那是可以事先避免的。
    void updateButtonStates();

    // 把右側所有顯示欄位清空。載入失敗、來源路徑變更、尚未選到任何一筆時
    // 都走這一條 —— 讓畫面上殘留前一筆的值會被當成這一筆的值讀。
    void clearInfoFields();

    PPS2_0DevTool *m_shell;
    LogInfoWidgets m_widgets;

    QStandardItemModel *m_sourceModel;

    // 當前功能的來源路徑。外殼為每個功能各自保有一份，功能端收到
    // sourcePathChanged 時要先比對功能名稱才決定要不要處理。
    QString m_sourcePath;

    // 這一次開著的期間，哪一份 log 建過哪一張單。清單上會顯示成
    // 「a.log → PROJ-123」，而第二次對同一批按 Create 時會先提醒。
    // **只活在記憶體裡** —— 關掉工具就沒了。
    QHash<QString, QString> m_issueByLog;
};

#endif // LOGINFO_H
