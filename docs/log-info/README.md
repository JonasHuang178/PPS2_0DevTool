# Log Info

讀 log 檔案、把其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

> **這個功能還沒做完。** 目前只有版面與來源清單 —— 解析 log 內容、
> Export JSON 與 Export Jira Report 的需求尚未定案，兩個匯出鈕因此是停用的。

## 畫面

| 區塊 | 內容 |
|---|---|
| **Source**（左） | 來源路徑該層的 `.log` 檔案清單；右下角 Export JSON 與 Export Jira Report |
| **Pattern Info** | Author、Version |
| **Log Info** | Execute Time、Result |
| **Device Info** | Device Name、Capacity、Version、Model Number、Serial Number、Chip ID |
| **Git Info** | Pattern / Common lib C / Common lib CPP 三個分頁，各有 Name、Branch、SHA |

右側所有欄位都是唯讀的顯示欄位。

## 來源路徑

這個功能**使用畫面上方共用的來源路徑欄位**，而那個值是各功能私有的：在這個分頁
改路徑不會牽動其他分頁，切回來時欄位會還原成這個功能自己的值（還原不算變更，
不會重新掃描）。

清單的內容是**來源路徑該層的 `.log`，不遞迴**：

- 子目錄裡的 `.log` 不會出現。這是刻意的 —— 整棵樹掃下去在大型來源樹上
  會是幾千筆，而使用者要挑的是這一次執行產生的那幾份。
- 副檔名比對**不分大小寫**，`.LOG` 照樣收。Windows 的檔案系統本身就不分，
  只收小寫會讓使用者看不到自己明明放在那裡的檔案。
- 排序是**自然排序**：`run2.log` 排在 `run10.log` 之前，且不分大小寫。
  排序在腳本端做，所以命令列拿到的順序與畫面上看到的相同。

## 已知行為

| 情況 | 行為 |
|---|---|
| 來源路徑為空 | 不呼叫腳本，清單直接清空（那會是一次注定失敗的呼叫） |
| 目錄裡沒有任何 `.log` | 成功，清單為空，不跳訊息框 |
| 來源路徑不是一個目錄 | 腳本回 FAIL，跳錯誤訊息框，清單清空 |
| 掃描失敗 | 清單清空 —— 保留失敗前的內容會讓使用者誤以為那是當前路徑的內容 |
| 切換到這個分頁 | 重新掃描一次 |

## 不開 Qt 怎麼跑

見 [`cli.md`](cli.md)。
