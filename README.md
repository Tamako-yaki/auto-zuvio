#  Zuvio 自動點名

## 功能特色

- 🔐 支援完整郵箱地址或學號自動補全
- 📍 自訂 GPS 資訊設定
- 🔄 自動登入測試和重試機制
- 📊 完整的日誌記錄
- 🧪 完整的單元測試覆蓋
- 🚀 GitHub Actions 自動化 CI/CD

## 安裝說明

### 使用 uv（推薦）

```bash
# 安裝 uv
pip install uv

# 建立虛擬環境
uv venv

# 啟動虛擬環境
source .venv/bin/activate

# 安裝基本依賴
uv pip install -r requirements.txt
```

### 使用 pip

```bash
# 建立虛擬環境
python -m venv .venv

# 啟動虛擬環境
source .venv/bin/activate  # Linux/macOS
# 或
.venv\Scripts\activate     # Windows

# 安裝依賴
pip install -r requirements.txt
```

## 開發環境設定

如果您要進行開發，請安裝開發依賴：

```bash
# 使用 uv
uv pip install -r requirements-dev.txt

# 或使用 pip
pip install -r requirements-dev.txt
```

## 使用方式

```bash
# 執行程式
python main.py

# 執行測試
python -m pytest tests/ -v

# 執行測試並生成覆蓋率報告
python -m pytest tests/ -v --cov=main --cov-report=html

# 使用測試腳本
python run_tests.py --coverage --verbose
```

## 長時間執行

程式啟動後會持續監控，**可以一直放著執行，不需要在每堂課前重啟**：

- 每次簽到只會記錄「該次簽到的 rollcall id」，同一門課下一堂課的新簽到仍會自動簽到，
  同一則簽到也不會重複送出
- 簽到成功後該堂課仍會繼續監控，不會被永久跳過
- 登入狀態會定期更新（預設每 20 分鐘），若 Zuvio 回應登入頁或 401/403，
  會自動重新登入並重試該次簽到
- 課程清單會定期更新（預設每 60 分鐘），加選的課程也會被監控
- 同一次簽到若連續失敗，最多重試 3 次後放棄該次簽到，下一則簽到仍會正常處理
- 重新登入若失敗會進入冷卻（30 秒起，最多 15 分鐘），避免短時間內大量送出登入請求

若要調整這些行為，可在 `config.ini` 加入（所有欄位皆為選填）：

```ini
[monitor]
session_refresh_minutes = 20
course_refresh_minutes = 60
max_checkin_attempts = 3
```

## 測試

### 執行所有測試
```bash
python -m pytest tests/ -v
```

### 執行特定測試
```bash
python -m pytest tests/test_auth_service.py -v
```

### 測試覆蓋率
```bash
python -m pytest tests/ --cov=main --cov-report=html
```

## 程式碼品質檢查

### 格式化程式碼
```bash
black .
isort .
```

### 程式碼檢查
```bash
flake8 .
mypy main.py
```

### 安全性檢查
```bash
bandit -r main.py
safety check
```

## 專案結構

```
auto-zuvio/
├── main.py                 # 主程式
├── requirements.txt        # 基本依賴
├── requirements-dev.txt    # 開發依賴
├── pytest.ini            # pytest 配置
├── run_tests.py          # 測試執行腳本
├── tests/                # 測試目錄
│   ├── __init__.py
│   ├── test_main.py
│   ├── test_auth_service.py
│   ├── test_config_manager.py
│   ├── test_course_service.py
│   ├── test_user_credentials.py
│   └── test_zuvio_auto_checker.py
└── .github/
    └── workflows/
        └── test.yml      # GitHub Actions 工作流程
```

## 依賴套件說明

### 基本依賴 (requirements.txt)
- `requests` - HTTP 請求處理
- `beautifulsoup4` - HTML 解析
- `configparser` - 配置檔案處理

### 測試依賴
- `pytest` - 測試框架
- `pytest-cov` - 測試覆蓋率
- `pytest-mock` - Mock 功能

### 開發依賴 (requirements-dev.txt)
- `black` - 程式碼格式化
- `flake8` - 程式碼檢查
- `isort` - import 排序
- `mypy` - 類型檢查
- `bandit` - 安全性檢查
- `safety` - 依賴安全性檢查

## 授權

MIT License

## 貢獻

歡迎提交 Issue 和 Pull Request！

## 注意事項

- 請確保您的網路連線穩定
- 首次使用需要設定帳號密碼和位置資訊
- 建議在正式使用前先測試登入功能
- 程式可長時間執行，中途不需要重啟；若電腦休眠或斷網，恢復後會自動重新登入繼續監控
