Yêu cầu: Windows x64, Python 3.12 trở lên, Git.

```powershell
git clone https://github.com/crowjay1807/273-fm-tool.git
cd 273-fm-tool
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m fl27.desktop
```

Thư viện sử dụng: `PySide6-Essentials`, `numpy`, `pyqtdarktheme-fork` (giao diện), `qtawesome` (icon).

### Tự đóng gói file `.exe`

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm 273FMTool.spec
```

Kết quả nằm tại `dist/273FMTool/273FMTool.exe`.

### Chạy kiểm thử

```powershell
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v
```

> Một số test cần bản cài game thật tại `C:\Games\SP Football Life 2027` và file baseline `data/p0/baseline/EDIT00000000`. Nếu thiếu, các test này sẽ tự bỏ qua.
