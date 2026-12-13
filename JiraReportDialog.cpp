#include "JiraReportDialog.h"

#include "debug.h"
#include "pps2_0devtool.h"

#include <QCheckBox>
#include <QDateTime>
#include <QDir>
#include <QElapsedTimer>
#include <QFileDialog>
#include <QFileInfo>
#include <QGroupBox>
#include <QFile>
#include <QHash>
#include <QHBoxLayout>
#include <QJsonArray>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QPixmap>
#include <QPushButton>
#include <QRegExp>
#include <QScrollArea>
#include <QTextStream>
#include <QVBoxLayout>

namespace {

// 對話框的固定尺寸。
//
// 固定而不是可拖動，與主視窗、ProcessingDialog 一致 —— 尺寸會不會被拖動
// 不該因視窗而異。寬度 1000 是為了讓右邊的示意圖放得下一張十欄的表而不必
// 橫向捲動；高度 600 容得下左欄十幾列，加上底下的 Function Argument、選項與按鈕。
const int kDialogWidth  = 1000;
const int kDialogHeight = 600;

// 左欄清單的寬度。固定寬度而不是依內容伸縮：內容一換，兩欄的分界就會跳，
// 而使用者在兩次開啟之間記得的是「清單在左邊那一條」。
const int kListWidth = 175;

// Jira Report Function 的所在位置。相對於執行檔目錄 —— 和腳本路徑同一個
// 基準（見 PythonRunner::resolveScriptPath），因為它們是同一包東西。
const char *kFunctionRoot = "scripts/log_info/export_jira_report/function";

// 兩支入口腳本。
const char *kPlanScript =
        "scripts/log_info/export_jira_report/log_info_plan_jira_report.py";
const char *kExportScript =
        "scripts/log_info/export_jira_report/log_info_export_jira_report.py";

// 一個樣式資料夾必須有的那一支。
const char *kFunctionScript = "export_jira_report.py";
const char *kDemoImage      = "demo.png";

// 樣式要使用者填的那一格：**有這個檔案才顯示那一格**，檔案的第一行就是它的
// 標籤（例如 `Gitlab Repo Path`）。
//
// 為什麼是一個文字檔而不是從 export_jira_report.py 裡讀：Qt 這一側不跑 Python，
// 也不為了一段要顯示的字、每點一次清單就起一支腳本。
const char *kArgumentFile = "input.txt";

// 那一格的預設值從樣式的 export_jira_report.py 讀：最上面那一行
//
//     ARGUMENT_DEFAULT = "群組/專案"
//
// 名稱固定，每個樣式都一樣 —— 名稱由樣式自己取的話，Qt 這一側要先知道去找
// 什麼，那就變成每個樣式都要再登記一次。
//
// 只認這一種寫法：單引號或雙引號的一行字串，後面可以接註解。認不出來就當作
// 沒有預設值（那一格留空），不會因此失敗 —— 這是為了方便，不是必要的設定。
// 這也是 Qt 這一側唯一會去看 .py 內容的地方，刻意只用一條夠窄的規則，不要
// 讓它長成一個 Python 剖析器。
const char *kArgumentDefaultPattern =
        "^\\s*ARGUMENT_DEFAULT\\s*=\\s*([\"'])(.*)\\1\\s*(#.*)?$";

// 使用者在那一格填過的值，依樣式名稱記住。
//
// 只活在這次執行期間（static 而不是寫進設定檔）：切去別的樣式再切回來、關掉
// 對話框再開一次，值都還在 —— 那是同一次整理工作中最常發生的事。跨次執行要
// 固定的值，樣式自己最上面的常數本來就在（例如 Normal 的 GITLAB_REPO_PATH）。
QHash<QString, QString> s_arguments;

// 設定檔裡 7z 執行檔路徑的鍵名。
const char *kSevenZipKey = "SevenZip_Exe_Path";

// 清單項目上存放樣式資料夾完整路徑的角色。
const int kDirRole = Qt::UserRole + 1;

// 那個資料夾裡有沒有 export_jira_report.py。沒有的項目仍然列出來（使用者才知道工具
// 看得到它），但不能匯出。
const int kUsableRole = Qt::UserRole + 2;

} // namespace

JiraReportDialog::JiraReportDialog(PPS2_0DevTool *shell,
                                   const QStringList &logPaths,
                                   QWidget *parent)
    : QDialog(parent)
    , m_shell(shell)
    , m_logPaths(logPaths)
    , m_functionList(new QListWidget(this))
    , m_demoArea(new QScrollArea(this))
    , m_demoLabel(new QLabel(this))
    , m_argumentBox(new QWidget(this))
    , m_argumentLabel(new QLabel(this))
    , m_argumentEdit(new QLineEdit(this))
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

    m_functionList->setFixedWidth(kListWidth);
    m_functionList->setEditTriggers(QAbstractItemView::NoEditTriggers);
    m_functionList->setSelectionMode(QAbstractItemView::SingleSelection);

    m_demoLabel->setAlignment(Qt::AlignCenter);
    m_demoArea->setWidget(m_demoLabel);
    m_demoArea->setWidgetResizable(true);

    // 預設值照使用者給的版面：壓縮打勾、只收失敗的 log 不打勾。
    m_saveAsSevenZip->setChecked(true);
    m_onlyFailedLog->setChecked(false);

    // 標籤與輸入格同一列。整塊（m_argumentBox）由樣式的 input.txt 決定顯不
    // 顯示，但它住在 Export Argument 裡 —— 匯出前要給的東西只有一個地方，
    // 使用者不必分辨「這一格算設定還是算參數」。
    QHBoxLayout *const functionArgumentLayout = new QHBoxLayout(m_argumentBox);
    functionArgumentLayout->setContentsMargins(0, 0, 0, 0);
    functionArgumentLayout->addWidget(m_argumentLabel);
    functionArgumentLayout->addWidget(m_argumentEdit, 1);
    m_argumentBox->setVisible(false);

    QGroupBox *const arguments = new QGroupBox(QString("Export Argument"), this);
    QVBoxLayout *const argumentLayout = new QVBoxLayout(arguments);
    argumentLayout->addWidget(m_saveAsSevenZip);
    argumentLayout->addWidget(m_onlyFailedLog);
    argumentLayout->addWidget(m_argumentBox);

    QVBoxLayout *const rightLayout = new QVBoxLayout;
    // 多出來的高度全給示意圖（其餘三塊各自佔它們需要的高度就好）。不指定的
    // 話 Qt 會平均分，而示意圖被壓成一條時，那張圖就失去了存在的意義。
    rightLayout->addWidget(m_demoArea, 1);
    rightLayout->addWidget(arguments);
    rightLayout->addWidget(m_exportButton);

    QHBoxLayout *const mainLayout = new QHBoxLayout(this);
    mainLayout->addWidget(m_functionList);
    mainLayout->addLayout(rightLayout);

    connect(m_functionList, SIGNAL(itemSelectionChanged()),
            this, SLOT(onFunctionChanged()));
    connect(m_exportButton, SIGNAL(clicked()), this, SLOT(onExportClicked()));

    // 設定在這裡取一次。對話框開著的時候設定檔不會重讀，所以沒有必要每次
    // 按下 Export 都再問一次外殼。
    m_sevenZipPath = m_shell->getFunctionConfig(QString("Log Info"))
                     .value(QString(kSevenZipKey)).toString();

    loadFunctions();
    updateSevenZipState();
    updateExportState();
}

// ---------------------------------------------------------------------------
// 左欄：Jira Report Function
// ---------------------------------------------------------------------------

void JiraReportDialog::loadFunctions()
{
    const QString root = PythonRunner::resolveScriptPath(QString(kFunctionRoot));

    QDir dir(root);
    if (!dir.exists()) {
        // 整個資料夾不見了（部署時漏掉）。這裡不跳訊息框 —— 對話框才剛
        // 打開，一個空清單加上停用的 Export 已經說明了狀況，而訊息框會讓
        // 使用者必須先關掉它才看得到視窗。紀錄留在 log 裡給查的人。
        QTWarn(QString("Jira Report Function 目錄不存在：%1").arg(root));
        return;
    }

    // 名稱排序，與左側 log 清單一致。目錄列舉的順序是檔案系統給的，在不同
    // 機器上不一樣 —— 使用者記得的是「我的那一個在第三個」。
    const QStringList names =
            dir.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);

    for (int i = 0; i < names.size(); ++i) {
        const QString name = names.at(i);

        // 底線開頭的是範本與工具自己的東西，不是給人選的樣式。
        if (name.startsWith(QChar('_')))
            continue;

        const QString functionDir = dir.absoluteFilePath(name);
        const bool usable =
                QFileInfo(QDir(functionDir).filePath(QString(kFunctionScript)))
                .isFile();

        QListWidgetItem *const item = new QListWidgetItem(name, m_functionList);
        item->setData(kDirRole, functionDir);
        item->setData(kUsableRole, usable);

        if (usable) {
            item->setToolTip(functionDir);
        } else {
            // 列出來但標明不能用。整個跳過的話，使用者會以為工具沒看到他的
            // 資料夾，而真正的原因（少了 export_jira_report.py）他不會想到。
            item->setToolTip(QString("%1\n缺少 %2，無法匯出")
                             .arg(functionDir, QString(kFunctionScript)));
            item->setForeground(Qt::gray);
        }
    }

    // 預設選第一個。清單只有一項時尤其明顯 —— 不選的話使用者得先點一下那
    // 唯一的項目，Export 才會亮。
    if (m_functionList->count() > 0)
        m_functionList->setCurrentRow(0);
}

void JiraReportDialog::onFunctionChanged()
{
    // 先把剛剛那一格收起來。使用者填到一半去看別的樣式的示意圖是常有的事，
    // 回來發現要重打的話，下次他就不敢點了。
    if (!m_currentFunction.isEmpty())
        s_arguments.insert(m_currentFunction, m_argumentEdit->text());

    m_currentFunction = selectedFunctionName();

    showDemoImage(selectedFunctionDir());
    showFunctionArgument(selectedFunctionDir());
    updateExportState();
}

QString JiraReportDialog::selectedFunctionDir() const
{
    const QListWidgetItem *const item = m_functionList->currentItem();
    if (!item || !item->data(kUsableRole).toBool())
        return QString();
    return item->data(kDirRole).toString();
}

QString JiraReportDialog::selectedFunctionName() const
{
    const QListWidgetItem *const item = m_functionList->currentItem();
    return item ? item->text() : QString();
}

void JiraReportDialog::showEvent(QShowEvent *event)
{
    QDialog::showEvent(event);

    // 版面這時候才跑完，右欄的實際寬度到這裡才算得出來。
    applyDemoScaling();
}

void JiraReportDialog::showDemoImage(const QString &functionDir)
{
    m_demoPixmap = QPixmap();
    m_demoLabel->setPixmap(QPixmap());

    if (functionDir.isEmpty()) {
        m_demoLabel->setText(QString("請選擇左邊的 Jira Report Function"));
        return;
    }

    const QString imagePath = QDir(functionDir).filePath(QString(kDemoImage));

    QPixmap demo(imagePath);
    if (demo.isNull()) {
        // 示意圖不是必要的（樣式照樣跑得動），所以這裡是一行說明而不是錯誤。
        m_demoLabel->setText(QString("這個樣式沒有 %1").arg(QString(kDemoImage)));
        return;
    }

    m_demoLabel->setText(QString());
    m_demoPixmap = demo;
    applyDemoScaling();
}

QString JiraReportDialog::argumentDefault(const QString &functionDir)
{
    QFile file(QDir(functionDir).filePath(QString(kFunctionScript)));
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return QString();

    QTextStream in(&file);
    in.setCodec("UTF-8");
    // 多一層括號：少了它，這一行會被當成一個函式宣告（most vexing parse）。
    const QRegExp rule((QString(kArgumentDefaultPattern)));

    QString value;
    while (!in.atEnd()) {
        const QString line = in.readLine();
        if (rule.indexIn(line) >= 0) {
            value = rule.cap(2);
            break;          // 第一個就算數，和 Python 自己的「後面覆蓋前面」
                            // 不同；一個樣式寫兩次本來就是寫錯了
        }
    }
    file.close();
    return value;
}

void JiraReportDialog::showFunctionArgument(const QString &functionDir)
{
    if (functionDir.isEmpty()) {
        m_argumentEdit->clear();
        m_argumentBox->setVisible(false);
        return;
    }

    QFile file(QDir(functionDir).filePath(QString(kArgumentFile)));
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text)) {
        // 沒有 input.txt = 這個樣式不需要輸入。整塊收起來。
        m_argumentEdit->clear();
        m_argumentBox->setVisible(false);
        return;
    }

    QTextStream in(&file);
    in.setCodec("UTF-8");       // 說明文字是中文；不指定的話在不同系統上會亂碼
    const QString text = in.readAll().trimmed();
    file.close();

    if (text.isEmpty()) {
        QTWarn(QString("%1 是空的，那一格不顯示：%2")
               .arg(QString(kArgumentFile), functionDir));
        m_argumentEdit->clear();
        m_argumentBox->setVisible(false);
        return;
    }

    // 第一行就是標籤。多寫的行忽略 —— 那一格旁邊放得下的只有一個短詞。
    const int breakAt = text.indexOf(QChar('\n'));
    const QString label = (breakAt < 0 ? text : text.left(breakAt)).trimmed();

    // 填過的值優先；還沒填過的話用樣式自己寫的預設值。「填過」包含清空：
    // 使用者把預設值刪掉是一個決定，切出去再切回來不該把它變回來。
    m_argumentEdit->setText(s_arguments.contains(m_currentFunction)
                            ? s_arguments.value(m_currentFunction)
                            : argumentDefault(functionDir));

    m_argumentLabel->setText(label + QString("："));
    m_argumentBox->setVisible(true);
}

void JiraReportDialog::applyDemoScaling()
{
    if (m_demoPixmap.isNull())
        return;

    // 比面板寬的時候縮到寬度剛好，不放大小圖。放大會糊掉，而這張圖存在的
    // 唯一理由就是讓人看清楚那張表長什麼樣。
    const int available = m_demoArea->viewport()->width();
    if (available > 0 && m_demoPixmap.width() > available)
        m_demoLabel->setPixmap(
                    m_demoPixmap.scaledToWidth(available,
                                               Qt::SmoothTransformation));
    else
        m_demoLabel->setPixmap(m_demoPixmap);
}

// ---------------------------------------------------------------------------
// 選項
// ---------------------------------------------------------------------------

void JiraReportDialog::updateSevenZipState()
{
    QString reason;
    if (m_sevenZipPath.isEmpty())
        reason = QString("設定檔未設定 Function / Log Info / %1")
                 .arg(QString(kSevenZipKey));
    else if (!QFileInfo(m_sevenZipPath).isFile())
        reason = QString("7z 執行檔不存在：%1").arg(m_sevenZipPath);

    if (reason.isEmpty()) {
        m_saveAsSevenZip->setEnabled(true);
        m_saveAsSevenZip->setToolTip(m_sevenZipPath);
        return;
    }

    // 勾不起來，而且說得出為什麼。讓它勾得起來的話，使用者會選完存檔路徑、
    // 等整輪跑完，才在最後一步看到「7z 不在」。
    m_saveAsSevenZip->setChecked(false);
    m_saveAsSevenZip->setEnabled(false);
    m_saveAsSevenZip->setToolTip(reason);
    QTWarn(QString("Save as .7z 停用：%1").arg(reason));
}

void JiraReportDialog::updateExportState()
{
    m_exportButton->setEnabled(!selectedFunctionDir().isEmpty()
                               && !m_logPaths.isEmpty());
}

// ---------------------------------------------------------------------------
// 匯出
// ---------------------------------------------------------------------------

void JiraReportDialog::onExportClicked()
{
    const QString functionDir = selectedFunctionDir();
    if (functionDir.isEmpty())
        return;     // 鈕本來就該是停用的，這是第二道保險

    if (!m_saveAsSevenZip->isChecked()) {
        // 不打包就沒有檔案要存，直接開工。
        runExport(QString());
        return;
    }

    // 勾了設定之後又被改掉的情況（使用者在對話框開著的時候刪了 7z）。
    updateSevenZipState();
    if (!m_saveAsSevenZip->isEnabled()) {
        m_shell->showUI_ErrorMessageBox(
                    QString("無法打包：%1").arg(m_saveAsSevenZip->toolTip()));
        return;
    }

    // 建議檔名裡有機種版本，而版本只有解析過才知道 —— 所以先跑一支只做
    // 規劃的腳本。這一步同時檢查清單上的 log 是不是同一個機種版本：不是的
    // 話在使用者挑存檔位置之前就失敗，而不是讓他挑完、等完才說不行。
    QJsonArray logPathArray;
    for (int i = 0; i < m_logPaths.size(); ++i)
        logPathArray.append(m_logPaths.at(i));

    QJsonObject params;
    params.insert(QString("function_name"), selectedFunctionName());
    params.insert(QString("log_paths"), logPathArray);
    params.insert(QString("only_failed"), m_onlyFailedLog->isChecked());

    m_shell->runFunctionScript(
                QString("Log Info"), QString(kPlanScript),
                QString("plan_jira_report"), params,
                [this](const PythonRunner::PythonRunnerResult &result) {
        if (!result.success) {
            m_shell->showUI_ErrorMessageBox(
                        QString("無法匯出：%1").arg(failureReason(result)));
            return;
        }

        const QString suggested =
                result.data.value(QString("suggested_name")).toString();

        // 預設目錄用來源路徑，但使用者可以改 —— log 常放在唯讀或共用的網路
        // 磁碟上，寫不進去。與 Export JSON 同一個做法。
        const QString suggestedPath =
                QDir(m_shell->getUI_sourcePathLineEditText()).filePath(suggested);

        const QString archivePath = QFileDialog::getSaveFileName(
                    this, QString("儲存 Jira Report 壓縮檔"),
                    suggestedPath, QString("7z (*.7z)"));
        if (archivePath.isEmpty())
            return;     // 使用者取消

        runExport(QDir::toNativeSeparators(archivePath));
    });
}

void JiraReportDialog::runExport(const QString &archivePath)
{
    QTDebug(QString("[Log Info] 產生 Jira 報告：%1，%2 份 log，%3")
            .arg(selectedFunctionName())
            .arg(m_logPaths.size())
            .arg(archivePath.isEmpty() ? QString("不打包") : archivePath));

    QJsonArray logPathArray;
    for (int i = 0; i < m_logPaths.size(); ++i)
        logPathArray.append(m_logPaths.at(i));

    QJsonObject params;
    params.insert(QString("function_dir"),
                  QDir::toNativeSeparators(selectedFunctionDir()));
    params.insert(QString("log_paths"), logPathArray);
    params.insert(QString("only_failed"), m_onlyFailedLog->isChecked());
    params.insert(QString("archive_path"), archivePath);

    // 那一格的內容原樣交給樣式。工具不看它的內容 —— 要填什麼是樣式在
    // input.txt 裡自己說的，Qt 這一側不該對它有任何假設。
    params.insert(QString("argument"), m_argumentEdit->text().trimmed());

    // 耗時從這裡起算 —— 使用者挑存檔路徑花的時間不是工具花的時間，把它算
    // 進去的話，「這一批要跑多久」這個數字就沒有意義了。
    QElapsedTimer *const timer = new QElapsedTimer;
    timer->start();

    m_shell->runFunctionScript(
                QString("Log Info"), QString(kExportScript),
                QString("export_jira_report"), params,
                [this, timer](const PythonRunner::PythonRunnerResult &result) {
        const qint64 elapsedMs = timer->elapsed();
        delete timer;

        if (!result.success) {
            m_shell->showUI_ErrorMessageBox(
                        QString("產生 Jira 報告失敗：%1").arg(failureReason(result)));
            return;
        }

        // 結果視窗用外殼那一個共用的，不是這裡自己開一個：AI Analysis 的
        // 結果也走同一個視窗，兩邊長得不一樣的話使用者得重新認一次。
        //
        // 不給開啟目錄的入口（folder 傳空字串）：壓縮檔存在哪裡是使用者自己
        // 剛剛在存檔對話框裡選的，他知道在哪。這個視窗要做的事只有一件 ——
        // 把中間那段 HTML 複製走。
        m_shell->showResultDialog(
                    QString("Export Jira Report"),
                    result.data.value(QString("html")).toString(),
                    elapsedMs, QString(), QString("Update to Jira"));
    });

    // runFunctionScript() 回 false 的情況（腳本不存在、Python 起不來、正在忙）
    // 由外殼跳訊息框，但 onDone 不會被呼叫 —— 計時器會留在那裡。這是一次
    // sizeof(QElapsedTimer) 的洩漏，發生在使用者已經看到錯誤訊息的路徑上；
    // 改成成員變數的話要多管「上一次的還在跑嗎」，而外殼本來就不允許同時跑兩支。
}

QString JiraReportDialog::failureReason(
        const PythonRunner::PythonRunnerResult &result)
{
    if (!result.message.isEmpty())
        return result.message;
    if (!result.hasJson)
        return QString("腳本沒有回傳結果（exit code %1）").arg(result.exitCode);
    return QString("未提供失敗原因");
}
