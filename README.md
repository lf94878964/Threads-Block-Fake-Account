# Threads Fake Follower Blocker

自動檢查自己 Threads 帳號最新的粉絲，把粉絲數過少（預設少於 10 位）的帳號視為假帳號並封鎖的 Python 腳本。每次處理的結果都會寫入紀錄檔，重新啟動後不會重複檢查。

使用 Playwright 連接到你自己開啟的 Chrome，模擬一般手動操作：重新整理個人頁、開啟粉絲名單、進入對方個人頁、依序點選「更多 > 封鎖 > 確認」。

> [!WARNING]
> **使用前請務必閱讀下方「警告」章節。** 本工具會對你的帳號執行真實的封鎖操作，並可能違反平台服務條款，後果由使用者自行承擔。

## 警告

> [!CAUTION]
> **帳號風險**
> 自動化操作（高頻率重新整理、大量封鎖）可能被 Threads / Meta 判定為異常行為，導致帳號被限制功能、暫時停權，甚至永久停權。作者不對任何帳號損失負責。

> [!CAUTION]
> **可能誤封真人**
> 判斷依據只有「粉絲數少於門檻」。剛註冊的新用戶、不常使用的真實帳號，粉絲數同樣很少，會被誤判為假帳號並封鎖。請務必先用 `"dry_run": true` 試跑，確認判定結果符合預期後再啟用封鎖。

> [!CAUTION]
> **僅限操作自己的帳號**
> 本工具只應用於管理自己的帳號與自己的粉絲名單。禁止用於騷擾、大量操作他人帳號或任何違反平台規範的用途。

> [!WARNING]
> **遠端偵錯埠的安全性**
> 啟動 Chrome 時開啟的 `--remote-debugging-port` 允許任何能連到該埠的程式完整控制該 Chrome。請只綁定在本機（預設即是），不要對外網路開放，並使用專用的 `--user-data-dir`，不要用你日常使用的 Chrome 設定檔。用完後關閉該 Chrome。

> [!WARNING]
> **不要把登入資料與紀錄上傳到 GitHub**
> `--user-data-dir` 指向的資料夾（例如 `chrome-threads`）內含登入 Cookie。`records.csv` 內含其他使用者的帳號名稱，`debug_block.png` 截圖可能包含帳號資訊。這些都不可以被提交到公開儲存庫。專案附的 `.gitignore` 已排除這些檔案，請不要移除。

> [!WARNING]
> **上傳前檢查 config.json**
> 如果你在 `config.json` 填了真實帳號，上傳前請改回範本值 `your_username`，除非你願意公開。

> [!NOTE]
> **介面改版**
> 腳本依照 Threads 網頁目前的介面（繁體中文，亦相容英文的 `followers` / `Block` 文字）撰寫。Threads 改版後按鈕位置或文字可能變動，導致腳本失效，需要自行調整。

> [!NOTE]
> **免責聲明**
> 本專案以現狀提供，不附帶任何明示或暗示的保證。使用本工具即表示你理解並接受上述所有風險。

## 專案檔案

| 檔案 | 說明 |
| --- | --- |
| `block.py` | 主程式 |
| `config.json` | 設定檔 |
| `records.csv` | 處理紀錄，第一次執行後自動產生 |
| `debug_block.png` | 找不到封鎖選單時自動產生的除錯截圖 |
| `LICENSE` | MIT 授權 |
| `.gitignore` | 排除登入資料、紀錄與截圖 |

## 運作流程

1. 在你的個人頁重新整理（F5），點「N 位粉絲」開啟粉絲名單。
2. 取名單最上面（最新加入）的幾位尚未檢查過的帳號。
3. 一次進入一個帳號的個人頁，讀取其粉絲數。
4. 粉絲數少於門檻：依序點「更多（⋯）」、「封鎖」、確認視窗的「封鎖」，等待約 3 秒。
5. 無論是否封鎖，把結果寫入 `records.csv`，立即回到自己的個人頁，重新開啟粉絲名單，繼續檢查下一個帳號。
6. 名單中沒有新帳號時，隨機等待 4 到 10 秒後再重新整理。
7. 按 Ctrl+C 停止，程式會印出本次執行的統計。

## 安全機制

- 預設為試跑模式（`"dry_run": true`），只印出判定結果，不執行封鎖。
- 讀不到粉絲數的帳號不會被封鎖，最多重試 2 次後略過。
- 確認視窗標題必須是「封鎖 + 該帳號名稱」才會按下確認，帳號對不上就取消。
- 每小時封鎖數量上限（預設 60），達到上限後暫停 5 分鐘。
- 操作過程中若意外開出新分頁，會在下一輪自動關閉。
- 找不到封鎖選單時，會印出診斷資訊並將畫面存成 `debug_block.png`。
- 啟動時會檢查設定檔，帳號還是範本值、數值不合理時會直接停止並說明原因。

## 需求

- Python 3.9 以上
- Google Chrome
- Playwright

```bash
pip install playwright
```

因為是連接到你自己的 Chrome，不需要執行 `playwright install`。

## 使用方式

### 1. 以偵錯模式開啟 Chrome

先完全關閉所有 Chrome 視窗（包含系統匣的背景程序），再用下列指令開啟。

Windows（命令提示字元）：

```bat
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\chrome-threads"
```

macOS（終端機）：

```bash
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222 --user-data-dir="$HOME/chrome-threads"
```

`--user-data-dir` 一定要指定。新版 Chrome 在使用預設資料夾時會忽略遠端偵錯埠。

### 2. 登入 Threads

在剛開啟的 Chrome 中手動登入 Threads。登入狀態會保存在 `--user-data-dir` 資料夾中，之後不需要重複登入。

> 不建議使用 Playwright 自己啟動的瀏覽器登入，Meta 會偵測到自動化瀏覽器，導致登入畫面一直無法通過。這也是本專案改為連接自己 Chrome 的原因。

### 3. 修改設定

編輯 `config.json`，至少將 `my_username` 改成你的帳號（不含 `@`）。

### 4. 執行

```bash
python block.py
```

也可以指定其他設定檔：

```bash
python block.py --config other.json
```

出現提示後確認 Chrome 已登入，按 Enter 開始。先以 `"dry_run": true` 觀察輸出，輸出中的 `[假帳號]` 判定都正確後，再將 `dry_run` 改成 `false`。

### 輸出範例

```
[19:30:01] 模式：試跑（不會真的封鎖），門檻：粉絲少於 10 位
[19:30:01] 紀錄檔：C:\code\threads\records.csv（已載入 0 個處理過的帳號）
[19:30:12] [正常] @example_user 粉絲 152
[19:30:20] [假帳號] @fake_account 粉絲 0
[19:30:24]   已封鎖 @fake_account
[19:30:31] [略過] @private_user 讀不到粉絲數（第 1 次）
```

## 設定說明（config.json）

JSON 格式不支援註解，各欄位說明如下：

| 欄位 | 預設值 | 說明 |
| --- | --- | --- |
| `my_username` | `"your_username"` | 你的 Threads 帳號，不含 `@`。必須修改，否則程式不會執行 |
| `debug_port` | `9222` | Chrome 遠端偵錯埠，需與啟動 Chrome 的指令一致 |
| `threshold` | `10` | 粉絲數少於此值視為假帳號 |
| `check_top_n` | `10` | 每次檢查粉絲名單最上面幾位 |
| `refresh_min`, `refresh_max` | `4`, `10` | 名單沒有新帳號時，隨機等待的秒數範圍 |
| `max_blocks_per_hour` | `60` | 每小時封鎖數量上限 |
| `dry_run` | `true` | `true` 只印出判定結果，`false` 才會真的封鎖 |
| `records_file` | `"records.csv"` | 紀錄檔名稱，相對路徑以 `block.py` 所在資料夾為基準 |

建議把重新整理間隔拉長、把 `max_blocks_per_hour` 調低，以降低帳號被限制的風險。

## 紀錄功能（records.csv）

每處理一個帳號就追加寫入一行，檔案以 UTF-8 編碼，可直接用 Excel 開啟。

| 欄位 | 說明 |
| --- | --- |
| `time` | 處理時間 |
| `username` | 帳號名稱 |
| `followers` | 當時讀到的粉絲數，讀不到則為空白 |
| `action` | 處理結果，見下表 |
| `note` | 備註 |

`action` 的值：

| 值 | 說明 |
| --- | --- |
| `normal` | 粉絲數足夠，視為正常帳號 |
| `blocked` | 已封鎖 |
| `dry_run` | 試跑模式下判定為假帳號，沒有真的封鎖 |
| `skipped` | 多次讀不到粉絲數，已略過 |
| `failed` | 判定為假帳號，但封鎖流程失敗 |

重新啟動程式時會讀回紀錄，已經是 `normal`、`blocked`、`skipped` 的帳號不會再檢查。`dry_run` 的紀錄只在試跑模式下視為已處理，所以先試跑、確認無誤後改成正式模式，那些被判定為假帳號的帳號會被重新處理並封鎖。`failed` 的帳號下次啟動時會再試一次。

想重新檢查某個帳號，把它在 `records.csv` 中的那幾行刪掉即可。

## 疑難排解

**連不上 Chrome**
通常是啟動指令前沒有完全關閉所有 Chrome 視窗。請先結束所有 Chrome 程序，再用上面的指令重新開啟。

**登入畫面一直卡住**
請確認是在用指令開啟的 Chrome 中登入，而不是由 Playwright 啟動的瀏覽器。

**啟動後立刻顯示「請先在 config.json 把 my_username 改成……」**
`config.json` 的 `my_username` 還是範本值，請改成你的帳號。

**顯示「找不到封鎖選單」**
腳本會依「N 位粉絲」同一列最右側的圖示判斷「更多（⋯）」按鈕。若 Threads 改版導致失效，程式會印出該列圖示的位置並產生 `debug_block.png`，可據此調整 `block_current_profile` 函式。

**所有帳號都顯示「讀不到粉絲數」**
確認 Threads 介面語言為繁體中文或英文。其他語言需要自行修改 `COUNT_LOOSE`、`COUNT_STRICT` 與 `BLOCK_TEXT` 的比對文字。

**誤封了正常帳號**
可以在 Threads 的設定中，從已封鎖名單解除封鎖。同時請調低 `config.json` 的 `threshold`，降低誤判機率。

## 已知限制

- 判斷標準只有粉絲數，不會分析頭像、貼文、追蹤數等其他特徵。
- 僅處理粉絲名單最上面的 `check_top_n` 位，若短時間內湧入大量新帳號，可能來不及處理。
- 紀錄檔只記錄這支程式處理過的帳號，不會同步你在 Threads 上手動封鎖的帳號。

## 授權

本專案以 [MIT License](LICENSE) 授權。使用前請將 `LICENSE` 中的 `YOUR NAME` 改成你自己的名字。
