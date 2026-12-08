# Log Info

讀 log 檔案、把其中的 Pattern / Log / Device / Git 資訊顯示在畫面上。

> **這個功能還沒做完。** Export JSON 與 Export Jira Report 的需求尚未定案，
> 兩個匯出鈕因此是停用的。

## 畫面

| 區塊 | 內容 |
|---|---|
| **Log list**（左） | 來源路徑該層的 `.log` 檔案清單；右下角 Export JSON 與 Export Jira Report |
| **Pattern Info** | Author、Version |
| **Log Info** | Execute Time、Result |
| **Device Info** | Device Name、Capacity、Version、Minor、Model Number、Serial Number、Chip ID |
| **Git Info** | Pattern 分頁，有 Name、Branch、SHA |

右側所有欄位都是唯讀的顯示欄位。**在左邊清單點選一份 log，右側就填上那一份
的內容**；這個功能沒有「執行」鈕，選取本身就是操作。用鍵盤上下鍵移動選取也一樣。

值比欄位寬時（SHA、Chip ID）游標固定在開頭，完整內容在 tooltip 裡。

## log 的版面

**Device Info 的 7 欄規則已定案**：都在 `front_info`（檔案開頭那一段），每一欄
是「行首是鍵、接著冒號、取冒號後面」。

```
[Device Info]
DeviceName      : 0x5027
Capacity        : 1024 GB
Version         : EDFMB0.1
Minor           : 000102
ModelNumber     : SSD-E27T-1TB
SerialNumber    : 0123456789ABCDEF
Chip ID         : 98 3C 98 B3 76 D7 08 04
```

那個 `[Device Info]` 標頭**不參與比對** —— 規則只看行首的鍵。標頭在 sample 裡
純粹是給人看的。

其餘 12 欄（Pattern Info / Log Info / Git Info）的規則**尚未定案**：

| 欄位 | 現況 |
|---|---|
| Pattern Info 的 Author / Version | 已知**不在** `front_info`，區段待確認 |
| Log Info 的 Execute Time / Result | **已定案**：Result 吃 post 結果區塊的 `[Test Pass ]` / `[Test Fail ]`，Execute Time 是 `Time : 開始 -> 結束` 相減的時長 |
| Git Info 的 Branch / SHA | **已定案**：`post` 區段裡 `Binary(…) Version : …` 那一行 |
| Git Info 的 Name | 來源待定（不取版本字串裡的 category） |

這 12 欄暫時沿用舊的「`[子段落]` 標頭 + `鍵 : 值`」猜測表，對整份檔案取值 ——
那張表（`SECTIONS`）是**我照畫面的欄位名反推的，不是哪一支真實工具的輸出**。
規則一組一組進來，進來的那一組就從 `SECTIONS` 搬到 `FIELD_RULES`。

sample log 裡這 12 欄的位置也因此是暫定的（Pattern Info / Log Info 現在放在
`back_info`，只是為了不和 Device 的 `Version` 撞）。

讀 log 的能力放在 `script_utils/` 而不是這個功能底下，因為「讀 PPS log」是
一種技術能力，不是這個分頁的私有邏輯 —— CI、別的腳本、未來別的功能都可以
`from script_utils import pps_log_utils` 直接用。

兩份寫死內容的測試用 log 在 `scripts/log_info/samples/`
（`sample_pass.log` 與 `sample_fail.log`）。把來源路徑指到那個資料夾就能
在畫面上試。

解析規則刻意寬鬆，因為 log 是別的程式產生的：

| | |
|---|---|
| 不認得的段落與鍵 | 略過，不是錯誤 |
| 認得的段落裡缺的鍵 | 留空 |
| 大小寫與對齊用的空白 | 不影響比對 |
| 同一個鍵出現多次 | 後者覆蓋前者（log 通常是追加寫入的） |
| 段落外的鍵值行 | 略過 —— 執行紀錄那幾百行不會被誤收 |
| 無法以 UTF-8 解碼的位元組 | 以替代字元取代，不中止 |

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
| 清單換掉（重新掃描） | 右側欄位清空 |
| 選到的 log 一個欄位都解析不出來 | 成功，欄位全空，不跳訊息框（那是「不是這個版面」，不是錯誤） |
| 解析失敗（檔案不存在等） | 欄位清空並跳錯誤訊息框 |

## 不開 Qt 怎麼跑

見 [`cli.md`](cli.md)。
