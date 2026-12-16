Confluence 測試清單
====================

檔案都在同一個資料夾。建議照順序試，每一項只要回報「成功 / 失敗」就好。

1. 4_paste_me.html          ← 最重要的一項
   用瀏覽器打開 → 全選 Ctrl+A → 複製 Ctrl+C → Confluence 編輯頁面 Ctrl+V
   要看：表格有沒有成形？連結可不可以點？PASS / FAIL 有沒有顏色？

2. 5_tabs_candidates.txt
   裡面有 A~E 五種分頁寫法，一次試一個：
   Insert（+）→ Markup → Confluence wiki → 貼上
   要看：哪一個字母變成真的分頁？

3. 1_wiki_markup.txt
   同樣用 Insert → Markup → Confluence wiki 貼上。
   要看：表格、連結，以及 Result 那一欄的 {status} 有沒有變成彩色標籤？

4. 2_wiki_plain.txt
   和 3 一樣，但不用 {status}。3 失敗的話試這個。

5. 3_markdown.md
   Insert → Markup → Markdown（或直接貼進頁面）。
   要看：表格有沒有成形？

6. 分頁巨集的正式寫法（最準的一步）-> 看 6_curl_取storage_format.md

   以下是摘要：
   在編輯器裡手動插入 Tabs / Tab 巨集，各打一個字，存檔之後：
     Data Center：頁面右上「⋯」→ View Storage Format，整段複製給我
     Cloud：⋯ → Advanced → 或用 REST API
       /rest/api/content/<pageId>?expand=body.storage
   那一段會明確寫出巨集的名稱與參數（ac:name、ac:parameter），
   有了它我就不必猜，可以直接產出正確的格式。


7. 7_html_macro_tabs.html     ← 最新、最重要的一項
   既然 HTML 巨集可以用，這一份是「自己帶 CSS、自己做分頁」的完整報告。
   做法：編輯頁面 -> 插入 HTML 巨集 -> 把整個檔案的內容貼進巨集內容裡 -> 存檔。
   要看：
     - 上面的 Total Info 表格、黃底表頭、PASS 綠 / FAIL 紅有沒有出來？
     - 有沒有兩個分頁（mp_cpp / nand_cpp）？點了會不會切換？
     - 連結可不可以點？
   分頁是用 CSS 的 radio + label 做的，**沒有用 JavaScript** —— 巨集常常
   會把 script 濾掉，而 CSS 濾不掉。如果連 <style> 都被濾掉，表格還是會
   出來（只是沒有顏色與分頁），那也請告訴我。

--------------------------------------------------------------------
這個資料夾是暫時的（tmp/），測完就可以整個刪掉，不屬於工具的一部分。
