## Chạy từ mã nguồn và đóng gói

- Chạy trực tiếp từ mã nguồn:
  ```powershell
  python -m pip install -e .
  python -m fl27.desktop
  ```
- Chạy kiểm thử tự động:
  ```powershell
  $env:PYTHONPATH="src"
  python -m unittest discover -s tests -v
  ```
- Đóng gói file `.exe` bằng PyInstaller:
  ```powershell
  python -m PyInstaller --noconfirm 273FMTool.spec
  ```

