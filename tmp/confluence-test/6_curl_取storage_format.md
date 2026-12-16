# 取得 Confluence 的 storage format

目的：讓工具知道 **Tabs / Tab 巨集的真名與參數**，之後才產得出正確的內容。

> **不要把 token 貼進任何回報裡。** 下面都用環境變數帶入；回報時網址、空間
> 名稱要遮掉都沒關係，我只需要那段 XML。

## 第一步：手動做一個測試頁面

在 Confluence 編輯器裡：

1. 插入 **Tabs** 巨集
2. 裡面放 **兩個 Tab**，標題分別是 `mp_cpp` 與 `nand_cpp`
3. 每個 tab 裡隨便打一行字（`AAA` / `BBB`）
4. 存檔

## 第二步：找出 pageId

從瀏覽器網址列看：

| 部署 | 網址長相 | pageId |
|---|---|---|
| Data Center / Server | `.../pages/viewpage.action?pageId=123456789` | `123456789` |
| Cloud | `.../wiki/spaces/ABC/pages/123456789/My+Page` | `123456789` |

## 第三步：curl

### Data Center / Server（個人存取權杖）

```bash
export TOKEN='你的個人存取權杖'
export BASE='https://confluence.你的公司.com'
export PAGE='123456789'

curl -s -H "Authorization: Bearer $TOKEN" \
     "$BASE/rest/api/content/$PAGE?expand=body.storage" \
     -o storage.json
```

### Cloud（帳號 email + API token）

```bash
export EMAIL='你的帳號email'
export TOKEN='你的 API token'
export BASE='https://你的站台.atlassian.net/wiki'
export PAGE='123456789'

curl -s -u "$EMAIL:$TOKEN" \
     "$BASE/rest/api/content/$PAGE?expand=body.storage" \
     -o storage.json
```

### 把 XML 抽出來

```bash
# 有 jq
jq -r '.body.storage.value' storage.json

# 沒有 jq，用 python
python -c "import json;print(json.load(open('storage.json'))['body']['storage']['value'])"
```

### 不知道 pageId 時，用標題查

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
     "$BASE/rest/api/content?title=測試頁&spaceKey=ABC&expand=body.storage"
```

### Windows

- `cmd`：引號用雙引號，變數寫成 `%TOKEN%`
- PowerShell：`curl` 是 `Invoke-WebRequest` 的別名，請打 **`curl.exe`** 走真正的 curl
- 不想用 curl 的話，Data Center 的頁面右上 `⋯` → **View Storage Format** 也看得到同一段東西

## 第四步：要回報給我的內容

### 1. `body.storage.value` 那一整段 XML（最重要）

會長得像這樣：

```xml
<ac:structured-macro ac:name="tabs" ac:schema-version="1" ac:macro-id="...">
  <ac:rich-text-body>
    <ac:structured-macro ac:name="tab" ...>
      <ac:parameter ac:name="???">mp_cpp</ac:parameter>
      <ac:rich-text-body><p>AAA</p></ac:rich-text-body>
    </ac:structured-macro>
    ...
```

我要確認四件事：

- 外層巨集的 `ac:name` 是不是 `tabs`
- 內層的是不是 `tab`
- **標題那個參數叫什麼**（`title`？`label`？`name`？）
- tab 的內容包在 `<ac:rich-text-body>` 還是 `<ac:plain-text-body>`

### 2. 你用的路徑

`/wiki/rest/api/...`（Cloud）還是 `/rest/api/...`（Server/DC）。

### 3. curl 的結果

HTTP 200？還是 401 / 403 / 其他？這決定工具之後能不能直接發頁面。

### 4. 編輯器的 `+` 選單裡有沒有「Markup」

有的話，不走 API 也能用（貼 wiki markup 就能產生分頁）。
