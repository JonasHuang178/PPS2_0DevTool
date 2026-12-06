#include "LogInfo.h"

#include "debug.h"
#include "pps2_0devtool.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QLineEdit>
#include <QListView>
#include <QPushButton>
#include <QStandardItemModel>
#include <QTabWidget>

namespace {

// 清單項目上存放絕對路徑的角色。顯示的是檔名，要開檔時用的是這個。
const int kPathRole = Qt::UserRole + 1;

// 入口腳本依功能分組收在 scripts/<功能>/ 之下。
const char *kListSourceScript = "scripts/log_info/log_info_list_source.py";

// 腳本失敗時給使用者看的原因。腳本連結果 JSON 都沒回傳時 message 會是空的，
// 那種情況下顯示空字串等於什麼都沒說。
QString failureReason(const PythonRunner::PythonRunnerResult &result)
{
    if (!result.message.isEmpty())
        return result.message;
    if (!result.hasJson)
        return QString("腳本沒有回傳結果（exit code %1）").arg(result.exitCode);
    return QString("未提供失敗原因");
}

} // namespace

// 功能名稱。tab 標題與設定檔 Function 底下的鍵名都是這一個字串，
// 寫成函式而不是各處各寫一次字面值 —— 兩邊對不上的症狀是 tab 永遠被移除。
QString LogInfo::functionName()
{
    return QString("Log Info");
}

LogInfo::LogInfo(PPS2_0DevTool *shell, QObject *parent)
    : QObject(parent)
    , m_shell(shell)
    , m_sourceModel(new QStandardItemModel(this))
{
    // 設定在這裡取。目前尚未有需要讀的鍵，等需求確定後用
    // m_shell->getFunctionConfig(functionName()) 取自己的區塊。
}

void LogInfo::attachWidgets(const LogInfoWidgets &widgets)
{
    m_widgets = widgets;

    if (m_widgets.sourceView) {
        m_widgets.sourceView->setModel(m_sourceModel);
        m_widgets.sourceView->setEditTriggers(QAbstractItemView::NoEditTriggers);
        m_widgets.sourceView->setSelectionMode(
                    QAbstractItemView::SingleSelection);
    }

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
    QTDebug(QString("[%1] 進入功能").arg(functionName()));

    reloadSource();
}

void LogInfo::onSourcePathChanged(const QString &sourceFilePath,
                                  const QString &functionName_)
{
    // 來源路徑是各功能私有的，但 Qt 的訊號會送達所有已連接的 slot ——
    // 比對功能名稱之後才決定要不要處理。少了這個比對，使用者為了別的分頁
    // 調整路徑就會把本功能的清單換掉。
    if (functionName_ != functionName())
        return;

    QTDebug(QString("[%1] 來源路徑變更為 %2，重新掃描")
            .arg(functionName(),
                 sourceFilePath.isEmpty() ? QString("（空）") : sourceFilePath));

    reloadSource();
}

// ---------------------------------------------------------------------------
// 腳本
// ---------------------------------------------------------------------------

void LogInfo::reloadSource()
{
    // 來源路徑為空時不呼叫腳本 —— 那會是一次注定失敗的呼叫，使用者只會在
    // 每次清空路徑時看到一個錯誤訊息框。
    //
    // 路徑從外殼現讀，不自己留一份：外殼為每個功能各自保有來源路徑，這裡
    // 再存一份就是同一個值的第二個來源，遲早不一致。
    if (m_shell->getUI_sourcePathLineEditText().isEmpty()) {
        setSourceEntries(QList<FileEntry>());
        clearInfoFields();
        return;
    }

    m_shell->runFunctionScript(
                functionName(), QString(kListSourceScript),
                QString("list_source"), QJsonObject(),
                [this](const PythonRunner::PythonRunnerResult &result) {
        // 只有收到結果才動畫面。失敗時一律換成空清單：保留失敗前的舊內容
        // 會讓使用者誤以為那是當前來源路徑的內容。
        if (!result.success) {
            setSourceEntries(QList<FileEntry>());
            clearInfoFields();
            m_shell->showUI_ErrorMessageBox(
                        QString("取得 log 清單失敗：%1").arg(failureReason(result)));
            return;
        }

        setSourceEntries(parseFiles(result.data));

        // 清單換了，右側那一筆就不再屬於清單上的任何一項。
        clearInfoFields();
    });

    // runFunctionScript() 回 false 的情況（腳本檔案不存在、Python 起不來、
    // 或正在忙）由外殼負責跳訊息框，這裡不重複處理 —— 畫面維持原狀，因為
    // 那幾種失敗都不代表來源路徑的內容變了。
}

QList<LogInfo::FileEntry> LogInfo::parseFiles(const QJsonObject &data)
{
    QList<FileEntry> entries;

    // 順序照腳本給的來 —— 排序是那一步的產出的一部分，Qt 端不重排。
    const QJsonArray files = data.value(QString("files")).toArray();
    for (int i = 0; i < files.size(); ++i) {
        const QJsonObject item = files.at(i).toObject();

        FileEntry entry;
        entry.name = item.value(QString("name")).toString();
        entry.path = item.value(QString("path")).toString();
        if (entry.name.isEmpty())
            continue;

        entries.append(entry);
    }

    return entries;
}

// ---------------------------------------------------------------------------
// 畫面
// ---------------------------------------------------------------------------

void LogInfo::setSourceEntries(const QList<FileEntry> &entries)
{
    m_sourceModel->clear();
    for (int i = 0; i < entries.size(); ++i) {
        QStandardItem *item = new QStandardItem(entries.at(i).name);
        item->setData(entries.at(i).path, kPathRole);
        item->setToolTip(entries.at(i).path);
        m_sourceModel->appendRow(item);
    }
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
