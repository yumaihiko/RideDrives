# RideDrive

RideDrive 是一款免費使用的繁體中文桌面程式，可將 Google Drive、OneDrive、Dropbox、SFTP、FTP 和 FTPS 掛載為 Windows 磁碟或 Mac 資料夾。

![RideDrive 主畫面](screen.png)

## 開始使用

### 只需下載一份對應平台的安裝檔

- **Windows x64** 請雙擊 RideDrive.msi。安裝後會開啟 RideDrive，亦可從開始功能表啟動。首次使用按確認，程式會自動下載 [WinFsp](https://github.com/winfsp/winfsp) 2.2.26323，核對 SHA-256 並啟動安裝。需要網絡及管理員批准。RideDrive.exe 可單獨使用，也會檢查驅動。
- **Mac** 請開啟對應 Apple Silicon 或 Intel 的 DMG，將 RideDrive 拖進 Applications 後啟動。首次使用按確認會開啟內附的 [macFUSE](https://macfuse.github.io/) 5.5.0 安裝精靈，不用另行下載。按指示安裝並關閉精靈。macOS 可能要求在「隱私權與安全性」批准系統軟件及重新啟動。部分 Apple Silicon 機型需要額外系統安全設定，請先了解風險。
- 已偵測到驅動時會跳過安裝。若取消，可在主畫面左下角重試。移除 RideDrive 不會移除共用驅動。macFUSE 授權條款請參閱 [MACFUSE-LICENSE.txt](MACFUSE-LICENSE.txt)。
- WinFsp - Windows File System Proxy, Copyright (C) Bill Zissimopoulos

### 掛載步驟

1. 完成驅動安裝後開啟 RideDrive。
2. 按「新增連線」，為每個帳戶取英文名稱。雲端服務會開啟瀏覽器授權。OneDrive 使用 rclone 預設磁碟，企業租戶可能需要額外設定。
3. SFTP 輸入主機、連接埠、帳戶與密碼。留空密碼使用 SSH Agent。首次掛載未知主機時，請向管理員核對 SHA256 指紋。相符才按「是」，RideDrive 會把金鑰寫入畫面指定的 known_hosts 並自動重試。指紋不符請取消。已知主機金鑰變更時程式會阻止連線。
   FTP 預設使用 21 埠，會以明文傳送密碼與資料。建議選擇 FTPS 顯式 TLS（21）或隱式 TLS（990）。
4. 填入專案相對路徑如 `projects/web`，或留空使用預設目錄。按「掛載磁碟」再「開啟資料夾」。Windows 可在「磁碟代號」指定 Z: 或其他代號，每條連線會分別記住選擇。若代號已被佔用，請換一個或選「自動」。自動模式優先用 R 槽，Mac 使用 ~/RideDrive/連線名稱。可切換連線掛載多個帳戶。
5. 儲存並關閉檔案，等待上傳數字歸零後再卸載。程式檢查等待中、傳輸中和錯誤狀態，無法阻止其他程式在最後一刻寫入。意外關機後請用相同帳戶和路徑重新掛載，確認雲端檔案後才清理快取。

## 修改現有連線

先關閉檔案並卸載，選取連線後按「編輯連線」。可以修改顯示名稱與遠端資料夾，原有連線識別名稱及 Mac 掛載路徑保持不變。SFTP、FTP 和 FTPS 支援修改主機、連接埠、帳戶和密碼。只修改名稱或路徑時密碼留空即可保留原設定。更換伺服器或帳戶前請先完成上傳，並重新提供登入資料。不同伺服器使用獨立快取。若要更換雲端授權帳戶或協定，請新增連線。

## 開發與效能

- 預設目錄快取 10 分鐘，多人協作為 15 秒。外部修改可能延遲，按「重新整理」清除目錄快取後重開資料夾。避免兩邊同改一份檔案。
- 內容按需快取，預讀 4 MiB，快取目標上限每個掛載 10 GiB、48 小時。使用中或待上傳檔案可能超過限制。關檔後約 2 秒開始回寫，完成前本機存檔不代表已同步。
- 雲端首次讀取仍受網絡、服務配額及小檔案數量影響。建議只掛載專案子目錄，將依賴、建置輸出、資料庫與頻繁寫入的 Git 工作目錄留在本機。這不是備份或完整 POSIX 檔案系統。
- 家目錄 .ridedrive 內含帳戶、快取和日誌。SFTP 密碼僅混淆，權杖與快取沒有額外加密。建議使用 SSH Agent 和系統磁碟加密。請勿分享該資料夾。移除連線前先卸載並退出，於服務端撤銷授權。
- 測試以本機 HTTP 來源量度重複 GET 次數，沒有量度真實雲端延遲或與 RaiDrive 比較。

## 打包

推送 main、v 開頭標籤或手動執行 GitHub Actions 的 Package RideDrive。成功後到該次執行的 Artifacts 下載 windows-latest、macos-15（Apple Silicon）或 macos-15-intel。Windows 產物含 MSI 與 EXE。Mac 產物為含驅動安裝映像的 DMG。

本機可在對應平台使用 Python 3.12 和 curl，於專案根目錄執行以下指令。macOS 可使用 python3。Windows 需 .NET SDK 及 WiX 5 所需執行階段。

```sh
python -m pip install -r requirements.txt
python build.py
```

建置會下載並核對 rclone SHA-256，執行快取與離線 UI 測試，再用 PyInstaller 打包，確認程式能載入圖示及執行內附引擎。產物位於 dist。Linux 僅跑測試。以上測試不包含實際系統掛載、OAuth 或 SFTP 認證。

rclone 採 MIT 授權，見 RCLONE-LICENSE.txt。[Qt for Python](https://www.qt.io/qt-for-python) 使用開源版，見 [Qt 授權及原始碼](https://code.qt.io/cgit/pyside/pyside-setup.git/)。

## 自動發佈與保留政策

三個平台全部打包成功後，[GitHub Releases](https://github.com/yumaihiko/RideDrives/releases/latest) 會自動提供 MSI、EXE、兩款 DMG 及 SHA256SUMS.txt。一般版本以 v0.2 加上 Actions 執行序號命名，推送 v 開頭的標籤則沿用標籤名稱。

每次流程結束時只保留最近三次 Package RideDrive 執行紀錄。更早且已完成的紀錄、日誌與 Actions 暫存產物會被刪除。正在執行的工作會跳過。每次成功發佈後只保留最近兩個正式 Release 和附件，歷史 Git 標籤保留。

## 效能與驗證

檔案資料直接經由 Go 編寫的 rclone 與系統驅動傳輸。Python / Qt 管理連線與畫面，無需將每份檔案複製到 Python。開啟程式直接讀取連線名稱，無需額外啟動 rclone。無磁碟時停止輪詢，最小化時只檢查子程序。每個開啟檔案的記憶體讀取緩衝由 4 MiB 減至 512 KiB，磁碟仍保留 4 MiB 預讀，適合大量小檔案。大檔案吞吐量會受儲存裝置和網絡環境影響。

Linux 測試機以 Qt offscreen 啟動七次，量度至首次處理畫面事件。啟動時間中位數由 246.5 ms 降至 162.5 ms，該時點介面常駐記憶體中位數由 71.3 MiB 降至 64.0 MiB。測試不包含 Windows EXE 解壓、已掛載的磁碟、網絡傳輸或作業系統快取。

本機執行 `python test_cache.py` 可核對首次與重複讀取的 HTTP GET 次數，`python test_ui.py` 可檢查連線介面、背景任務、閒置計時器及卸載保護。使用測試伺服器驗證了 FTP 及 SFTP 的檔案上傳下載。實際雲端 OAuth、FTPS 握手、驅動安裝及掛載仍需在目標裝置驗證。

## Windows 啟動修正與安裝驗證

如果舊版開啟時顯示 `QLockFile.tryLock() takes exactly one argument`，請關閉錯誤視窗並安裝最新 MSI，再從開始功能表開啟 RideDrive。無需刪除 .ridedrive 或重新設定帳戶。單檔 EXE 使用者請換用新版 EXE。

MSI 在安裝階段展開執行環境，日常使用建議選 MSI，避免每次開啟單檔 EXE 都要解壓。啟動時以零等待取得單一執行個體鎖。自測會實際取得鎖、顯示主視窗、檢查第二次取鎖失敗及啟動 rclone。Windows Actions 會在臨時環境安裝 MSI、啟動兩次再解除安裝，自測期間略過驅動安裝對話框。

## 登入啟動和自動掛載

- 勾選「登入時啟動 RideDrive」即可在登入 Windows 或 macOS 時自動開啟。Windows 請使用安裝版或將 EXE 放在固定位置，Mac 請先移至 Applications。移動或移除程式前先取消勾選。
- 選取連線、設定路徑與磁碟代號，勾選「啟動時自動掛載此連線」。可為多條連線分別設定，兩個選項預設均關閉。第一次請先手動掛載並核對伺服器指紋。
- 登入啟動後可從系統匣或 Mac 選單列的 RideDrive 騎士圖示開啟視窗。有掛載時關閉視窗會隱藏至系統匣（如可用），要結束請先卸載全部磁碟。若登入時網絡未就緒，請待連線恢復後手動掛載。


## 排查 SFTP 連線逾時

先留空「遠端資料夾」，按「測試連線」。部分主機面板顯示的 /home/container/ 是容器內路徑，SFTP 登入時可能已直接進入該資料夾。確認預設目錄可用後，再選擇需要的子目錄。請使用服務商提供的 SFTP 主機、連接埠和完整帳戶名稱。

RideDrive 使用 SFTP 子系統，略過額外的 SSH Shell 與遠端雜湊指令偵測。遇到逾時會檢查主機連接埠、SSH 回應以及預設目錄。程式不會在指定目錄失敗時自行掛載其他路徑。

## Google Drive 登入及錯誤日誌

1. 新增 Google Drive 連線後，請保持授權視窗開啟。在同一部電腦完成瀏覽器登入。若瀏覽器沒有開啟，按「重新開啟登入頁」，或按「複製登入連結」後貼到同一部電腦的瀏覽器。請勿分享登入網址。
2. 若返回 localhost 失敗，請確認代理允許 127.0.0.1:53682 且沒有其他授權程式佔用此埠。取消後重新登入，舊連結不會繼續有效。已有連線可先卸載，再到「編輯連線 → 重新授權」登入原帳戶。
3. 失敗時點選左側「錯誤日誌 → 複製日誌」。診斷摘要只記錄時間、平台、服務、步驟、錯誤分類及耗時，不包含密碼、授權網址或完整指令。請只分享相關行，不要上傳整個 .ridedrive 資料夾或引擎原始日誌。

瀏覽器視窗和故障診斷由 RideDrive 管理，OAuth 回呼、權杖更新、傳輸及磁碟掛載使用 rclone。雲端連線需要對應服務提供的權限。
