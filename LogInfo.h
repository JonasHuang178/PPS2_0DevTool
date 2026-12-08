#ifndef LOGINFO_H
#define LOGINFO_H

#include "PythonRunner.h"

#include <QList>
#include <QModelIndex>
#include <QObject>
#include <QString>

QT_BEGIN_NAMESPACE
class QStandardItemModel;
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
    QPushButton *exportJsonButton;
    QPushButton *exportJiraReportButton;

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
    QLineEdit  *gitPatternNameEdit;
    QLineEdit  *gitPatternBranchEdit;
    QLineEdit  *gitPatternShaEdit;
    QLineEdit  *gitCommonLibCNameEdit;
    QLineEdit  *gitCommonLibCBranchEdit;
    QLineEdit  *gitCommonLibCShaEdit;
    QLineEdit  *gitCommonLibCppNameEdit;
    QLineEdit  *gitCommonLibCppBranchEdit;
    QLineEdit  *gitCommonLibCppShaEdit;

    LogInfoWidgets()
        : sourceView(Q_NULLPTR)
        , exportJsonButton(Q_NULLPTR)
        , exportJiraReportButton(Q_NULLPTR)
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
        , gitPatternNameEdit(Q_NULLPTR)
        , gitPatternBranchEdit(Q_NULLPTR)
        , gitPatternShaEdit(Q_NULLPTR)
        , gitCommonLibCNameEdit(Q_NULLPTR)
        , gitCommonLibCBranchEdit(Q_NULLPTR)
        , gitCommonLibCShaEdit(Q_NULLPTR)
        , gitCommonLibCppNameEdit(Q_NULLPTR)
        , gitCommonLibCppBranchEdit(Q_NULLPTR)
        , gitCommonLibCppShaEdit(Q_NULLPTR) {}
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
    // 清單上選到的那一筆換了。解析那一份 log 並把結果填進右側欄位。
    void onSourceCurrentChanged(const QModelIndex &current,
                                const QModelIndex &previous);

private:
    // 清單中的一筆。顯示 name，保存 path ——
    // 完整路徑前綴完全相同又很長，顯示出來只會撐爆清單寬度。
    struct FileEntry
    {
        QString name;
        QString path;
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

    // 把右側所有顯示欄位清空。載入失敗、來源路徑變更、尚未選到任何一筆時
    // 都走這一條 —— 讓畫面上殘留前一筆的值會被當成這一筆的值讀。
    void clearInfoFields();

    PPS2_0DevTool *m_shell;
    LogInfoWidgets m_widgets;

    QStandardItemModel *m_sourceModel;

    // 當前功能的來源路徑。外殼為每個功能各自保有一份，功能端收到
    // sourcePathChanged 時要先比對功能名稱才決定要不要處理。
    QString m_sourcePath;
};

#endif // LOGINFO_H
