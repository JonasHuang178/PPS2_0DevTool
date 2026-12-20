#ifndef LOGSCRIPTDIALOG_H
#define LOGSCRIPTDIALOG_H

#include <QDialog>
#include <QList>
#include <QPair>
#include <QString>
#include <QStringList>

QT_BEGIN_NAMESPACE
class QListWidget;
class QPlainTextEdit;
class QPushButton;
QT_END_NAMESPACE

// Execute Log Script 的對話框：左邊是腳本清單，右邊是那一支在說明自己做
// 什麼，底下一顆 Execute。
//
// 為什麼不是右鍵的子選單（上一版的做法）：選單只放得下名字。腳本是使用者
// 自己寫的，名字再怎麼取也說不清楚「它會對這份 log 做什麼、產出什麼」，而
// 按下去就直接跑了 —— 看不到說明就只能用猜的。
//
// 右邊那段說明取腳本裡的 `DESCRIPTION`（寫給使用者看的，英文），沒有那個
// 變數就退而取開頭的 docstring。說明和程式在同一個檔案裡，改了程式忘了改
// 說明的那種不一致就不會發生。
class LogScriptDialog : public QDialog
{
    Q_OBJECT

public:
    // scripts 是 (顯示名稱, 完整路徑)，由呼叫端掃出來。
    explicit LogScriptDialog(const QList<QPair<QString, QString> > &scripts,
                             const QString &logName,
                             QWidget *parent = Q_NULLPTR);

    // 按下 Execute 時選的那一支；取消時是空字串。
    QString selectedPath() const;

private slots:
    // 換選到的腳本：右邊換成它的說明，並重算 Execute 能不能按。
    void onSelectionChanged();

private:
    // 一支 .py 的說明：先找 DESCRIPTION，再退回開頭的 docstring。
    static QString describe(const QString &path);

    // `NAME = "…"` 的值（三引號可跨行）；找不到回空字串。
    static QString valueOf(const QStringList &lines, const QString &name);
    static QString firstDocstring(const QStringList &lines);

    QList<QPair<QString, QString> > m_scripts;

    QListWidget    *m_list;
    QPlainTextEdit *m_description;
    QPushButton    *m_execute;
};

#endif // LOGSCRIPTDIALOG_H
