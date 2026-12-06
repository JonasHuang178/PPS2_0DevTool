#include "LogInfo.h"

#include "debug.h"
#include "pps2_0devtool.h"

#include <QLineEdit>
#include <QListView>
#include <QPushButton>
#include <QTabWidget>

// 功能名稱。tab 標題與設定檔 Function 底下的鍵名都是這一個字串，
// 寫成函式而不是各處各寫一次字面值 —— 兩邊對不上的症狀是 tab 永遠被移除。
QString LogInfo::functionName()
{
    return QString("Log Info");
}

LogInfo::LogInfo(PPS2_0DevTool *shell, QObject *parent)
    : QObject(parent)
    , m_shell(shell)
{
    // 設定在這裡取。目前尚未有需要讀的鍵，等需求確定後用
    // m_shell->getFunctionConfig(functionName()) 取自己的區塊。
}

void LogInfo::attachWidgets(const LogInfoWidgets &widgets)
{
    m_widgets = widgets;

    clearInfoFields();

    // 匯出鈕先停用。
    //
    // 功能需求尚未定案，兩個鈕還沒有要呼叫的腳本 —— 可按卻什麼都不發生的
    // 按鈕比停用的按鈕難查：使用者會以為是匯出失敗，而不是「這一版還沒做」。
    if (m_widgets.exportJsonButton)
        m_widgets.exportJsonButton->setEnabled(false);
    if (m_widgets.exportJiraReportButton)
        m_widgets.exportJiraReportButton->setEnabled(false);
}

void LogInfo::enterFunction()
{
    QTDebug(QString("%1：進入功能（來源路徑 %2）")
            .arg(functionName(),
                 m_sourcePath.isEmpty() ? QString("未設定") : m_sourcePath));

    // 載入行為待需求確定。
}

void LogInfo::onSourcePathChanged(const QString &sourceFilePath,
                                  const QString &functionName)
{
    // 來源路徑是各功能私有的，但訊號會送達所有已連接的 slot ——
    // 比對功能名稱之後才決定要不要處理。
    if (functionName != LogInfo::functionName())
        return;

    m_sourcePath = sourceFilePath;

    QTDebug(QString("%1：來源路徑變更為 %2")
            .arg(LogInfo::functionName(),
                 sourceFilePath.isEmpty() ? QString("（空）") : sourceFilePath));

    // 路徑變了，畫面上那一筆就不再是這個路徑的結果。
    clearInfoFields();
}

void LogInfo::clearInfoFields()
{
    QLineEdit *const edits[] = {
        m_widgets.patternAuthorEdit,
        m_widgets.patternVersionEdit,
        m_widgets.logExecuteTimeEdit,
        m_widgets.logResultEdit,
        m_widgets.deviceNameEdit,
        m_widgets.deviceCapacityEdit,
        m_widgets.deviceVersionEdit,
        m_widgets.deviceModelNumberEdit,
        m_widgets.deviceSerialNumberEdit,
        m_widgets.deviceChipIdEdit,
        m_widgets.gitPatternNameEdit,
        m_widgets.gitPatternBranchEdit,
        m_widgets.gitPatternShaEdit,
        m_widgets.gitCommonLibCNameEdit,
        m_widgets.gitCommonLibCBranchEdit,
        m_widgets.gitCommonLibCShaEdit,
        m_widgets.gitCommonLibCppNameEdit,
        m_widgets.gitCommonLibCppBranchEdit,
        m_widgets.gitCommonLibCppShaEdit
    };

    for (unsigned i = 0; i < sizeof(edits) / sizeof(edits[0]); ++i) {
        if (edits[i])
            edits[i]->clear();
    }
}
