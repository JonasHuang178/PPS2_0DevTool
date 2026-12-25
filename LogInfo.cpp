#include "LogInfo.h"

#include "LogScriptDialog.h"
#include "ReportDialog.h"
#include "debug.h"
#include "pps2_0devtool.h"

#include <QBrush>
#include <QElapsedTimer>
#include <QInputDialog>
#include <QMenu>
#include <QMessageBox>
#include <QColor>
#include <QDateTime>
#include <QDir>
#include <QFont>
#include <QFileDialog>
#include <QCheckBox>
#include <QJsonArray>
#include <QJsonObject>
#include <QLineEdit>
#include <QListView>
#include <QPushButton>
#include <QLabel>
#include <QStandardItemModel>
#include <QTabWidget>

namespace {

// 清單項目上存放絕對路徑的角色。顯示的是檔名，要開檔時用的是這個。
const int kPathRole = Qt::UserRole + 1;

// 這一份算不算失敗。「哪一份算失敗」由列表腳本決定（它看檔名），Qt 只負責
// 畫紅字和過濾 —— 判定規則變了只要改腳本。
const int kFailedRole = Qt::UserRole + 2;

// 右鍵選單用得到的幾支腳本與資料夾。相對於執行檔目錄，和別處同一個基準
// （見 PythonRunner::resolveScriptPath）。
const char *kCreateJiraScript  = "scripts/log_info/log_info_create_jira.py";
const char *kCommentJiraScript = "scripts/log_info/log_info_comment_jira.py";
const char *kRunLogScript = "scripts/log_info/log_info_run_log_script.py";
const char *kLogScriptRoot = "scripts/log_info/log_script";

// Log Script 的副檔名。一支 .py 就是一個腳本。
const char *kLogScriptSuffix = ".py";

// 子資料夾只往下找一層：分類用的一層夠了，再深下去清單上的路徑會長到看不懂。
const int kLogScriptDepth = 1;

// Log Script 跑完，輸出超過這麼多行就改用結果視窗。
//
// 腳本的產出是檔案，畫面上只要說「做完了、在哪裡」，一個訊息框就夠。但
// 腳本也可能回一大段（找不到表格時的診斷報告就是），而訊息框不能捲動、
// 不能選取 —— 那種長度得用結果視窗。
const int kMessageBoxLines = 12;

// 入口腳本依功能分組收在 scripts/<功能>/ 之下。
const char *kListSourceScript = "scripts/log_info/log_info_list_source.py";
const char *kParseScript      = "scripts/log_info/log_info_parse.py";
const char *kExportScript     = "scripts/log_info/log_info_export.py";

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
        // 單選。「要跑哪幾份」由每一列的勾選框決定，和「現在在看哪一份」
        // 分開 —— 兩件事綁在同一個動作上的話，想看第三份的內容就會把前面
        // 勾好的選取弄丟。
        m_widgets.sourceView->setSelectionMode(
                    QAbstractItemView::SingleSelection);

        // 右鍵選單。有勾就作用在勾起來的那幾份，一個都沒勾就作用在游標底下
        // 那一行 —— 只想跑一份的時候不必先勾再點。
        m_widgets.sourceView->setContextMenuPolicy(Qt::CustomContextMenu);
        connect(m_widgets.sourceView, SIGNAL(customContextMenuRequested(QPoint)),
                this, SLOT(onSourceContextMenu(QPoint)));

        // 選到哪一筆就解析哪一筆 —— 這個功能沒有「執行」鈕，清單的選取
        // 本身就是操作。用 currentChanged 而不是 clicked：鍵盤上下鍵移動
        // 時也要跟著換，否則用鍵盤的人會看到欄位停在上一筆。
        connect(m_widgets.sourceView->selectionModel(),
                SIGNAL(currentChanged(QModelIndex,QModelIndex)),
                this, SLOT(onSourceCurrentChanged(QModelIndex,QModelIndex)));
    }

    // 搜尋框照 Single Building 那一格：同樣的標籤、同樣的 Clear 鈕、同樣
    // 區分大小寫，而且同樣「過濾會把選取清掉」—— 兩個分頁的清單看起來一
    // 樣，操作就不該不一樣。
    if (m_widgets.filterEdit)
        connect(m_widgets.filterEdit, SIGNAL(textChanged(QString)),
                this, SLOT(onFilterTextChanged(QString)));
    if (m_widgets.filterClearButton)
        connect(m_widgets.filterClearButton, SIGNAL(clicked()),
                this, SLOT(onFilterClearClicked()));

    if (m_widgets.onlyFailedCheck)
        connect(m_widgets.onlyFailedCheck, &QCheckBox::toggled,
                this, [this](bool) { applySourceFilter(); });

    if (m_widgets.exportJsonButton)
        connect(m_widgets.exportJsonButton, SIGNAL(clicked()),
                this, SLOT(onExportJsonClicked()));

    if (m_widgets.exportJiraReportButton)
        connect(m_widgets.exportJiraReportButton, SIGNAL(clicked()),
                this, SLOT(onExportJiraReportClicked()));

    if (m_widgets.exportConfluenceReportButton)
        connect(m_widgets.exportConfluenceReportButton, SIGNAL(clicked()),
                this, SLOT(onExportConfluenceReportClicked()));

    clearInfoFields();
    updateButtonStates();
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

void LogInfo::onSourceCurrentChanged(const QModelIndex &current,
                                     const QModelIndex &previous)
{
    Q_UNUSED(previous);

    if (!current.isValid()) {
        clearInfoFields();
        return;
    }

    parseLog(current.data(kPathRole).toString());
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

void LogInfo::parseLog(const QString &logPath)
{
    if (logPath.isEmpty()) {
        clearInfoFields();
        return;
    }

    QTDebug(QString("[%1] 解析 %2").arg(functionName(), logPath));

    QJsonObject params;
    params.insert(QString("log_path"), logPath);

    m_shell->runFunctionScript(
                functionName(), QString(kParseScript),
                QString("parse_log"), params,
                [this](const PythonRunner::PythonRunnerResult &result) {
        // 失敗時清空：留著上一筆的值會被當成這一筆的值讀，而那正是這個
        // 畫面唯一的用途。
        if (!result.success) {
            clearInfoFields();
            m_shell->showUI_ErrorMessageBox(
                        QString("解析 log 失敗：%1").arg(failureReason(result)));
            return;
        }

        // 一個欄位都沒找到仍然是 PASS（那是「這份 log 不是這個版面」，
        // 不是錯誤）—— 畫面上一整排空欄位已經把事實說清楚，不跳訊息框。
        applyInfo(result.data.value(QString("info")).toObject());
    });
}

// 把解析結果填進欄位。
//
// 每一欄都是「有就填、沒有就空」：腳本保證回傳完整的結構，缺的欄位是空字串，
// 所以這裡不需要為每一欄寫存在性判斷。
void LogInfo::applyInfo(const QJsonObject &info)
{
    const QJsonObject pattern      = info.value(QString("pattern")).toObject();
    const QJsonObject log          = info.value(QString("log")).toObject();
    const QJsonObject device       = info.value(QString("device")).toObject();
    const QJsonObject gitPattern   = info.value(QString("git_pattern")).toObject();

    struct Pair
    {
        const QJsonObject *source;
        const char        *key;
        QLineEdit         *edit;
    };

    const Pair pairs[] = {
        { &pattern,    "author",        m_widgets.patternAuthorEdit },
        { &pattern,    "version",       m_widgets.patternVersionEdit },
        { &log,        "execute_time",  m_widgets.logExecuteTimeEdit },
        { &log,        "result",        m_widgets.logResultEdit },
        { &device,     "name",          m_widgets.deviceNameEdit },
        { &device,     "capacity",      m_widgets.deviceCapacityEdit },
        { &device,     "version",       m_widgets.deviceVersionEdit },
        { &device,     "minor",         m_widgets.deviceMinorEdit },
        { &device,     "model_number",  m_widgets.deviceModelNumberEdit },
        { &device,     "serial_number", m_widgets.deviceSerialNumberEdit },
        { &device,     "chip_id",       m_widgets.deviceChipIdEdit },
        { &gitPattern, "category",      m_widgets.gitPatternCategoryEdit },
        { &gitPattern, "branch",        m_widgets.gitPatternBranchEdit },
        { &gitPattern, "sha",           m_widgets.gitPatternShaEdit },
    };

    for (unsigned i = 0; i < sizeof(pairs) / sizeof(pairs[0]); ++i) {
        if (!pairs[i].edit)
            continue;

        const QString value =
                pairs[i].source->value(QString(pairs[i].key)).toString();
        pairs[i].edit->setText(value);

        // 值比欄位寬時游標停在尾端會只看得到後半截。移到開頭，看到的是
        // 開頭那幾個字 —— SHA 與 Chip ID 都是前面那幾碼在認。
        pairs[i].edit->setCursorPosition(0);
        pairs[i].edit->setToolTip(value);
    }
}

void LogInfo::onExportJsonClicked()
{
    const QStringList paths = logPaths();
    if (paths.isEmpty())
        return;     // 鈕本來就該是停用的，這是第二道保險

    // 預設檔名帶時間戳。同一個來源路徑匯出兩次是常態（跑完一輪再跑一輪），
    // 固定檔名會讓第二次悄悄覆蓋第一次，而使用者按下「存檔」時不會多想。
    const QString suggested =
            QString("log_info_%1.json")
            .arg(QDateTime::currentDateTime().toString("yyyyMMdd_HHmm"));

    // 預設目錄用來源路徑，但使用者可以改。log 常放在唯讀或共用的網路磁碟
    // 上，寫不進去 —— 所以是「預設」而不是「固定」。
    const QString suggestedPath =
            QDir(m_shell->getUI_sourcePathLineEditText()).filePath(suggested);

    const QString outPath = QFileDialog::getSaveFileName(
                Q_NULLPTR, QString("匯出 Log Info JSON"),
                suggestedPath, QString("JSON (*.json)"));
    if (outPath.isEmpty())
        return;     // 使用者取消

    QTDebug(QString("[%1] 匯出 %2 份 log → %3")
            .arg(functionName()).arg(paths.size()).arg(outPath));

    QJsonArray logPathArray;
    for (int i = 0; i < paths.size(); ++i)
        logPathArray.append(paths.at(i));

    QJsonObject params;
    params.insert(QString("out_path"), QDir::toNativeSeparators(outPath));
    params.insert(QString("log_paths"), logPathArray);

    m_shell->runFunctionScript(
                functionName(), QString(kExportScript),
                QString("export_json"), params,
                [this](const PythonRunner::PythonRunnerResult &result) {
        if (!result.success) {
            m_shell->showUI_ErrorMessageBox(
                        QString("匯出 JSON 失敗：%1").arg(failureReason(result)));
            return;
        }

        // 成功時也跳訊息框：匯出的檔案不在畫面上，沒有任何視覺變化可以
        // 告訴使用者「好了、在這裡」。訊息裡帶路徑，他才知道去哪裡找。
        m_shell->showUI_InfoMessageBox(
                    QString("%1\n\n%2")
                    .arg(result.message,
                         result.data.value(QString("out_path")).toString()));
    });
}

void LogInfo::onExportJiraReportClicked()
{
    QTDebug(QString("[%1] 開啟 Export Jira Report").arg(functionName()));

    // 每次開啟都建一個新的。對話框還沒有任何需要跨次保留的狀態，而留一個
    // 成員活著就要自己管「清單換了之後裡面的內容還算不算數」。
    //
    // 父視窗給主視窗：少了它，對話框在 Windows 工作列會多出一個自己的項目，
    // 而且不會跟著主視窗一起置前。
    // 清單在對話框開啟的當下定下來 —— 對話框是強制回應的，開著的時候主視窗
    // 動不了，清單不會在它背後變。
    openReportDialog(ReportDialog::jiraKind());
}

void LogInfo::onExportConfluenceReportClicked()
{
    openReportDialog(ReportDialog::confluenceKind());
}

void LogInfo::openReportDialog(const ReportDialog::Kind &kind)
{
    ReportDialog dialog(m_shell, kind, logPaths(), m_shell);
    dialog.exec();
}

// ---------------------------------------------------------------------------
// 右鍵選單
// ---------------------------------------------------------------------------

void LogInfo::onSourceContextMenu(const QPoint &pos)
{
    if (!m_widgets.sourceView)
        return;

    const QModelIndex index = m_widgets.sourceView->indexAt(pos);
    if (!index.isValid())
        return;         // 點在空白處：不出選單，沒有對象可以作用

    const QString logPath = index.data(kPathRole).toString();

    // 有勾就跑勾起來的那幾份；一個都沒勾就跑游標底下這一行。
    QStringList targets = checkedLogPaths();
    const bool byCheck = !targets.isEmpty();
    if (!byCheck)
        targets << logPath;

    const QString logName = QFileInfo(logPath).fileName();
    const QString batch   = byCheck
            ? QString("勾選的 %1 份").arg(targets.size()) : logName;
    const QString reason  = jiraUnavailableReason();

    QMenu menu(m_widgets.sourceView);

    // Create 跟著勾選走（一份 log 一張單），Update 不行 —— 它只有一個
    // issue key 輸入框，N 份要對 N 張不同的單就得有一張對應表，那是另一
    // 個畫面。多選時直接停用並說明，比讓它偷偷只做一份好。
    QAction *const create = menu.addAction(
                QString("Create Jira（%1）").arg(batch));
    create->setEnabled(reason.isEmpty());
    if (!reason.isEmpty())
        create->setToolTip(reason);
    connect(create, &QAction::triggered, this, [this, targets]() {
        createJiraFromLogs(targets);
    });

    const bool tooMany = targets.size() > 1;
    QAction *const update = menu.addAction(
                QString("Update Jira（%1）")
                .arg(tooMany ? QString("不支援多份") : logName));
    update->setEnabled(reason.isEmpty() && !tooMany);
    if (!reason.isEmpty())
        update->setToolTip(reason);
    else if (tooMany)
        update->setToolTip(QString("一次只能更新一張單：這個動作要指定 issue "
                                   "key，而勾起來的 %1 份各自屬於哪一張單，"
                                   "工具沒有辦法知道。請只勾一份，或取消勾選"
                                   "後直接對某一行按右鍵。").arg(targets.size()));
    connect(update, &QAction::triggered, this, [this, logPath]() {
        updateJiraWithLog(logPath);
    });

    // 第三項開一個對話框讓人挑：選單只放得下名字，而腳本是使用者自己寫的，
    // 名字說不清楚它會做什麼。對話框右邊會顯示那一支開頭的說明。
    QAction *const scripts = menu.addAction(
                QString("Execute Log Script（%1）").arg(batch));
    const QList<QPair<QString, QString> > found = logScripts();
    scripts->setEnabled(!found.isEmpty());
    if (found.isEmpty())
        scripts->setToolTip(QString("%1 底下沒有任何 .py")
                            .arg(PythonRunner::resolveScriptPath(
                                     QString(kLogScriptRoot))));
    connect(scripts, &QAction::triggered, this, [this, targets, batch, found]() {
        LogScriptDialog dialog(found, targets.size() > 1
                               ? QString("%1 log").arg(batch) : batch, m_shell);
        if (dialog.exec() != QDialog::Accepted)
            return;
        const QString path = dialog.selectedPath();
        if (!path.isEmpty())
            runLogScript(targets, path);
    });

    // 一份一份點很煩，所以把「全勾／全清」放在這裡 —— 清單上方沒有空位，
    // 而這兩個動作本來就是在右鍵的情境下想到的。
    if (m_sourceModel->rowCount() > 1) {
        menu.addSeparator();
        QAction *const all = menu.addAction(
                    QString("全部勾選（%1 份）").arg(m_sourceModel->rowCount()));
        connect(all, &QAction::triggered, this, [this]() {
            setAllChecked(true);
        });
        QAction *const none = menu.addAction(QString("清除勾選"));
        none->setEnabled(byCheck);
        connect(none, &QAction::triggered, this, [this]() {
            setAllChecked(false);
        });
    }

    // 停用的項目預設不會顯示 tooltip，而那幾個 tooltip 正是「為什麼不能按」
    // 的唯一說明。
    menu.setToolTipsVisible(true);
    menu.exec(m_widgets.sourceView->viewport()->mapToGlobal(pos));
}

QString LogInfo::jiraUnavailableReason() const
{
    const QJsonObject config = m_shell->getFunctionConfig(functionName());

    if (config.value(QString("Jira_Server_URL")).toString().trimmed().isEmpty())
        return QString("設定檔未設定 Service / Jira_Server_URL");
    if (config.value(QString("Jira_Access_Token")).toString().trimmed().isEmpty())
        return QString("設定檔未設定 Service / Jira_Access_Token");
    return QString();
}

QList<QPair<QString, QString> > LogInfo::logScripts()
{
    QList<QPair<QString, QString> > found;

    const QString root = PythonRunner::resolveScriptPath(QString(kLogScriptRoot));
    collectLogScripts(root, QString(), 0, &found);

    // 名稱排序，與清單一致。目錄列舉的順序是檔案系統給的，在不同機器上不
    // 一樣，而使用者記得的是「我的那一支在第幾個」。
    std::sort(found.begin(), found.end());
    return found;
}

void LogInfo::collectLogScripts(const QString &dir, const QString &prefix,
                                int depth,
                                QList<QPair<QString, QString> > *found)
{
    QDir folder(dir);
    if (!folder.exists())
        return;

    const QStringList files =
            folder.entryList(QStringList() << QString("*%1")
                             .arg(QString(kLogScriptSuffix)),
                             QDir::Files, QDir::Name);
    for (int i = 0; i < files.size(); ++i) {
        const QString name = files.at(i);
        if (name.startsWith(QChar('_')))
            continue;       // _ 開頭的是範本與 __pycache__ 那類，不是給人選的

        found->append(qMakePair(prefix + name, folder.absoluteFilePath(name)));
    }

    if (depth >= kLogScriptDepth)
        return;

    const QStringList subs =
            folder.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
    for (int i = 0; i < subs.size(); ++i) {
        const QString sub = subs.at(i);
        if (sub.startsWith(QChar('_')) || sub.startsWith(QChar('.')))
            continue;
        collectLogScripts(folder.absoluteFilePath(sub),
                          prefix + sub + QString("/"), depth + 1, found);
    }
}

QString LogInfo::describeTargets(const QStringList &logPaths) const
{
    // 確認框裡要看得到**每一份的檔名**，不是只有一個數字 —— 數字對不對，
    // 只有把名字排出來才看得出來。太多就截斷，否則對話框會長到螢幕外。
    const int kShowAtMost = 10;
    QStringList names;
    for (int i = 0; i < logPaths.size() && i < kShowAtMost; ++i)
        names << QString("  %1").arg(QFileInfo(logPaths.at(i)).fileName());
    if (logPaths.size() > kShowAtMost)
        names << QString("  …另外 %1 份").arg(logPaths.size() - kShowAtMost);
    return names.join(QString("\n"));
}

void LogInfo::createJiraFromLogs(const QStringList &logPaths)
{
    if (logPaths.isEmpty())
        return;

    const int count = logPaths.size();

    // 已經建過單的那幾份。重跑整批（前一次跑到一半失敗）是常態，而那會
    // 在同一份 log 上建出第二張單 —— Jira 不會察覺，它只會照做。
    QStringList already;
    foreach (const QString &one, logPaths) {
        if (m_issueByLog.contains(one))
            already << QString("  %1 → %2").arg(QFileInfo(one).fileName(),
                                                m_issueByLog.value(one));
    }

    QString question = count > 1
            ? QString("要建立 %1 張新的 Jira issue 嗎？（一份 log 一張）")
              .arg(count)
            : QString("要用「%1」建立一張新的 Jira issue 嗎？")
              .arg(QFileInfo(logPaths.first()).fileName());

    question += QString("\n\n%1").arg(describeTargets(logPaths));

    if (!already.isEmpty())
        question += QString("\n\n⚠ 其中 %1 份這次開著的期間已經建過單了，"
                            "再建一次會多出新的單：\n%2")
                .arg(already.size()).arg(already.join(QString("\n")));

    question += QString("\n\n專案與類型由設定檔決定；標題、描述由 "
                        "log_info_create_jira.py 最上面的模板決定，"
                        "log 會一併上傳成附件。");

    // 建單是不可逆的：按錯了那張單就在那裡了，刪單多半還要管理員權限。
    // 預設鈕是「否」—— 連按 Enter 都不會建出東西。
    const QMessageBox::StandardButton answer = QMessageBox::question(
                Q_NULLPTR, QString("Create Jira"), question,
                QMessageBox::Yes | QMessageBox::No, QMessageBox::No);

    if (answer != QMessageBox::Yes)
        return;

    QJsonArray paths;
    foreach (const QString &one, logPaths)
        paths.append(one);

    QJsonObject params;
    params.insert(QString("log_paths"), paths);

    QTDebug(QString("[Log Info] Create Jira：%1 份").arg(count));

    const QStringList ordered = logPaths;

    m_shell->runFunctionScript(
                functionName(), QString(kCreateJiraScript),
                QString("create_jira"), params,
                [this, ordered](const PythonRunner::PythonRunnerResult &result) {
        if (!result.success) {
            m_shell->showUI_ErrorMessageBox(
                        QString("Create Jira 失敗：%1")
                        .arg(result.message.isEmpty()
                             ? QString("腳本沒有回傳結果") : result.message));
            return;
        }
        showCreatedIssues(ordered, result);
    });
}

void LogInfo::showCreatedIssues(const QStringList &ordered,
                                const PythonRunner::PythonRunnerResult &result)
{
    const QJsonArray issues = result.data.value(QString("issues")).toArray();

    QStringList rows;
    int made = 0;

    for (int i = 0; i < issues.size(); ++i) {
        const QJsonObject one = issues.at(i).toObject();
        const QString key = one.value(QString("key")).toString();
        const QString url = one.value(QString("url")).toString();
        const QString log = one.value(QString("log")).toString();

        if (key.isEmpty()) {
            rows << QString("%1 → <span style=\"color:#c0392b;\">失敗：%2"
                            "</span>")
                    .arg(log.toHtmlEscaped(),
                         one.value(QString("error")).toString().toHtmlEscaped());
            continue;
        }

        ++made;
        // 記住哪一份建了哪一張 —— 下一次對同一批按 Create 會先提醒，清單上
        // 也看得到。腳本回的順序和送出去的一樣。
        if (i < ordered.size())
            m_issueByLog.insert(ordered.at(i), key);

        rows << QString("%1 → <a href=\"%2\">%3</a>")
                .arg(log.toHtmlEscaped(), url.toHtmlEscaped(),
                     key.toHtmlEscaped());
    }

    markIssueKeys();

    // 用 HTML 而不是純文字，key 才點得開 —— 建完最常做的下一件事就是去看
    // 那張單，要人自己複製一串 key 再貼到瀏覽器是多餘的。
    QMessageBox box(QMessageBox::Information, QString("Create Jira"),
                    QString("<b>%1</b><br/><br/>%2")
                    .arg(result.message.toHtmlEscaped(),
                         rows.join(QString("<br/>"))));
    box.setTextFormat(Qt::RichText);
    box.setTextInteractionFlags(Qt::TextBrowserInteraction);
    box.exec();
}

void LogInfo::markIssueKeys()
{
    // 建過單的那幾列在名字後面掛上 key。路徑存在 role 裡，所以動顯示的文字
    // 不會影響任何功能。
    for (int row = 0; row < m_sourceModel->rowCount(); ++row) {
        QStandardItem *const item = m_sourceModel->item(row);
        if (!item)
            continue;
        const QString key = m_issueByLog.value(item->data(kPathRole).toString());
        const QString name = QFileInfo(item->data(kPathRole).toString())
                .fileName();
        item->setText(key.isEmpty() ? name
                                    : QString("%1 → %2").arg(name, key));
    }
}

void LogInfo::updateJiraWithLog(const QString &logPath)
{
    const QString name = QFileInfo(logPath).fileName();

    bool accepted = false;
    const QString key = QInputDialog::getText(
                Q_NULLPTR, QString("Update Jira"),
                QString("「%1」會上傳成那張單的附件，並留一則 comment。"
                        "描述不動。\n\nJira issue key（例如 PROJ-123）：")
                .arg(name),
                QLineEdit::Normal, QString(), &accepted).trimmed();

    if (!accepted || key.isEmpty())
        return;

    QJsonObject params;
    params.insert(QString("issue_key"), key);
    params.insert(QString("log_path"), logPath);

    QTDebug(QString("[Log Info] Update Jira：%1 -> %2").arg(name, key));

    m_shell->runFunctionScript(
                functionName(), QString(kCommentJiraScript),
                QString("comment_jira"), params,
                [this, key](const PythonRunner::PythonRunnerResult &result) {
        if (!result.success) {
            m_shell->showUI_ErrorMessageBox(
                        QString("Update Jira 失敗：%1")
                        .arg(result.message.isEmpty()
                             ? QString("腳本沒有回傳結果") : result.message));
            return;
        }

        const QString url = result.data.value(QString("issue_url")).toString();
        QString text = result.message.isEmpty()
                ? QString("已更新 %1").arg(key) : result.message;
        if (!url.isEmpty())
            text += QString("\n\n%1").arg(url);
        m_shell->showUI_InfoMessageBox(text);
    });
}

void LogInfo::runLogScript(const QStringList &logPaths,
                           const QString &scriptPath)
{
    if (logPaths.isEmpty())
        return;

    QJsonArray paths;
    foreach (const QString &one, logPaths)
        paths.append(one);

    QJsonObject params;
    params.insert(QString("script_path"), QDir::toNativeSeparators(scriptPath));
    // 一次把整批送下去，由入口腳本自己跑迴圈 —— 它每一份都叫一次腳本的
    // run()，所以腳本那邊拿到的還是「一份 log」，寫法一個字都不用改。
    // 在這裡開 N 個 Python 行程的話，每一份都要再付一次直譯器啟動與
    // import Pillow 的成本。
    params.insert(QString("log_paths"), paths);

    QElapsedTimer *const timer = new QElapsedTimer;
    timer->start();

    const QString name = QFileInfo(scriptPath).completeBaseName();
    const QString what = logPaths.size() > 1
            ? QString("%1 份 log").arg(logPaths.size())
            : QFileInfo(logPaths.first()).fileName();

    m_shell->runFunctionScript(
                functionName(), QString(kRunLogScript),
                QString("run_log_script"), params,
                [this, name, what, timer](const PythonRunner::PythonRunnerResult &result) {
        const qint64 elapsedMs = timer->elapsed();
        delete timer;

        if (!result.success) {
            m_shell->showUI_ErrorMessageBox(
                        QString("「%1」執行失敗：%2").arg(name,
                            result.message.isEmpty()
                            ? QString("腳本沒有回傳結果") : result.message));
            return;
        }

        const QString output =
                result.data.value(QString("output")).toString().trimmed();

        // 長的那種（多半是找不到表格時的診斷）還是走結果視窗 —— 訊息框
        // 不能捲動也不能選取，塞不下。
        if (output.count(QChar('\n')) + 1 > kMessageBoxLines) {
            m_shell->showResultDialog(name, output, elapsedMs);
            return;
        }

        m_shell->showUI_InfoMessageBox(
                    QString("「%1」對 %2 執行完成（%3 秒）%4")
                    .arg(name, what,
                         QString::number(elapsedMs / 1000.0, 'f', 1),
                         output.isEmpty()
                         ? QString() : QString("\n\n%1").arg(output)));
    });
}

QStringList LogInfo::checkedLogPaths() const
{
    QStringList paths;
    for (int row = 0; row < m_sourceModel->rowCount(); ++row) {
        const QStandardItem *const item = m_sourceModel->item(row);
        if (item && item->checkState() == Qt::Checked)
            paths.append(item->data(kPathRole).toString());
    }
    paths.removeAll(QString());
    return paths;
}


void LogInfo::setAllChecked(bool checked)
{
    for (int row = 0; row < m_sourceModel->rowCount(); ++row) {
        QStandardItem *const item = m_sourceModel->item(row);
        if (!item)
            continue;
        // 藏起來的那幾份不勾 —— 勾了也看不到，而「跑了五份、畫面上只有三
        // 份」是沒有人想解的謎。
        if (checked && m_widgets.sourceView
                && m_widgets.sourceView->isRowHidden(row))
            continue;
        item->setCheckState(checked ? Qt::Checked : Qt::Unchecked);
    }
}


QStringList LogInfo::logPaths() const
{
    // **只回畫面上看得到的那幾份。** 過濾開著的時候，匯出跟著過濾走 ——
    // 畫面上剩三份卻匯出十份，那份報告沒有人會相信。
    QStringList paths;
    for (int row = 0; row < m_sourceModel->rowCount(); ++row) {
        if (m_widgets.sourceView && m_widgets.sourceView->isRowHidden(row))
            continue;
        paths.append(m_sourceModel->item(row)->data(kPathRole).toString());
    }
    paths.removeAll(QString());
    return paths;
}

void LogInfo::onFilterTextChanged(const QString &)
{
    applySourceFilter();
}


void LogInfo::onFilterClearClicked()
{
    // 只清過濾文字，清單的內容和「只顯示 FAIL」都不動。
    if (m_widgets.filterEdit)
        m_widgets.filterEdit->clear();
}


void LogInfo::applySourceFilter()
{
    if (!m_widgets.sourceView)
        return;

    const bool onlyFailed = m_widgets.onlyFailedCheck
            && m_widgets.onlyFailedCheck->isChecked();

    int total = m_sourceModel->rowCount();
    int failed = 0;
    int shown = 0;

    // 和 Single Building 一樣用「包含這段字」而不是萬用字元比對：使用者打
    // 的 * 和 ? 是檔名裡的字，不是樣式。大小寫照那邊的規矩，區分。
    const QString needle = m_widgets.filterEdit
            ? m_widgets.filterEdit->text() : QString();

    for (int row = 0; row < total; ++row) {
        const QStandardItem *const item = m_sourceModel->item(row);
        const bool bad = item && item->data(kFailedRole).toBool();
        if (bad)
            ++failed;
        // 比對的是**檔名**，不是清單上顯示的字 —— 建過單的那幾列後面掛了
        // 「→ PPS2-123」，拿它一起比會讓人以為搜尋壞了。
        const QString name = item
                ? QFileInfo(item->data(kPathRole).toString()).fileName()
                : QString();
        const bool missed = !needle.isEmpty()
                && !name.contains(needle, Qt::CaseSensitive);
        const bool hide = (onlyFailed && !bad) || missed;
        m_widgets.sourceView->setRowHidden(row, hide);
        if (!hide)
            ++shown;
    }

    // **切換過濾就把勾選全部清掉。** 留著的話，勾選會分成「看得到的」和
    // 「被藏起來的」兩種，而使用者只看得到一種。先勾「只顯示 FAIL」再從
    // 剩下的裡面挑，是這個流程本來的用法。
    setAllChecked(false);

    if (m_widgets.sourceCountLabel) {
        QString text;
        const bool filtering = onlyFailed || !needle.isEmpty();
        if (total == 0)
            text.clear();
        else if (filtering)
            text = QString("顯示 %1 / %2 份").arg(shown).arg(total);
        else
            text = QString("%1 份，其中 %2 份 FAIL").arg(total).arg(failed);
        m_widgets.sourceCountLabel->setText(text);
    }

    updateButtonStates();
}


void LogInfo::updateButtonStates()
{
    // 清單是空的時候兩個鈕都停用：按下去只會得到一個錯誤訊息框（匯出）或
    // 一個空對話框（報告），兩者都是可以事先避免的。
    // 看得到幾份，不是總共幾份 —— 過濾到一份都不剩的時候，匯出按下去會
    // 得到一份空報告。
    const bool hasLogs = !logPaths().isEmpty();

    if (m_widgets.exportJsonButton)
        m_widgets.exportJsonButton->setEnabled(hasLogs);
    if (m_widgets.exportJiraReportButton)
        m_widgets.exportJiraReportButton->setEnabled(hasLogs);
    if (m_widgets.exportConfluenceReportButton)
        m_widgets.exportConfluenceReportButton->setEnabled(hasLogs);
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
        entry.failed = item.value(QString("failed")).toBool();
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

        // 勾選框：Execute Log Script 要跑哪幾份。預設都不勾 —— 預設全勾的
        // 話，只想跑一份的人每次都得先清掉一整排。
        item->setCheckable(true);
        item->setCheckState(Qt::Unchecked);

        // 失敗的那幾列紅色粗體。顏色與粗體一起上 —— 只有顏色的話，分不出
        // 紅綠的人在這個清單上看到的就是一片一樣的字。
        //
        // 「哪一份算失敗」由腳本決定（它看檔名），Qt 只負責畫。
        item->setData(entries.at(i).failed, kFailedRole);

        if (entries.at(i).failed) {
            item->setForeground(QBrush(QColor(192, 57, 43)));
            QFont font = item->font();
            font.setBold(true);
            item->setFont(font);
        }

        m_sourceModel->appendRow(item);
    }

    // 清單換了：過濾重新套一次（順便更新份數與按鈕狀態）。
    //
    // 過濾的勾選**不跟著重設** —— 換一個資料夾還想看 FAIL 是常態。但每一列
    // 的勾選一定是空的（新的 item 預設不勾），所以不會有上一批的殘留。
    applySourceFilter();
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
        m_widgets.deviceMinorEdit,
        m_widgets.deviceModelNumberEdit,
        m_widgets.deviceSerialNumberEdit,
        m_widgets.deviceChipIdEdit,
        m_widgets.gitPatternCategoryEdit,
        m_widgets.gitPatternBranchEdit,
        m_widgets.gitPatternShaEdit,
    };

    for (unsigned i = 0; i < sizeof(edits) / sizeof(edits[0]); ++i) {
        if (!edits[i])
            continue;

        edits[i]->clear();

        // tooltip 一併清掉。留著的話滑鼠停在空欄位上會冒出上一筆的值，
        // 而那是這個畫面最不該發生的事。
        edits[i]->setToolTip(QString());
    }
}
