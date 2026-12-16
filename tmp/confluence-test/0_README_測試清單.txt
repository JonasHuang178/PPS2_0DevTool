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


--------------------------------------------------------------------
這個資料夾是暫時的（tmp/），測完就可以整個刪掉，不屬於工具的一部分。
