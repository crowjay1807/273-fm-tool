# 273 FM Tool v1.0.0

**Jay Ho - Vua Bóng Đá 273**

Công cụ chỉnh sửa dữ liệu **SP Football Life 2027 (27.1.2)** trên Windows: cập nhật chỉ số cầu thủ, Transfer đội bóng, xuất file save `EDIT00000000` và đồng bộ với website `273.sainted.vn`.

## Cài đặt (Installation)

### Cách 1: Dùng bản `.exe` dựng sẵn

1. Yêu cầu: Windows 10/11 x64, đã cài SP Football Life 2027 (27.1.2).
2. Tải source hoặc bản build về, mở `dist/273FMTool/273FMTool.exe`. Giữ thư mục `_internal` nằm cạnh file `.exe`.
3. Lần đầu mở, chọn **Thư mục Game** (ví dụ `C:\Games\SP Football Life 2027`) và **Thư mục Save Game** (thư mục chứa `EDIT00000000`), rồi bấm **Quét dữ liệu**.

### Cách 2: Chạy từ mã nguồn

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

## Cách dùng

1. **Quét thư mục Game & Save Game** khi khởi động. Có thể bấm **Quét thư mục Game & Save…** để quét lại bất cứ lúc nào.
2. **Chỉnh sửa cầu thủ**:
   - Tìm theo tên, đội bóng hoặc ID. Chọn cầu thủ để xem hồ sơ, 25 chỉ số, kỹ năng và OVR ở 13 vị trí.
   - Sửa trực tiếp từng chỉ số, hoặc nhập **OVR mục tiêu** rồi bấm **Update**. Có thể chỉnh nhiều cầu thủ trước khi xuất save.
   - So sánh với chỉ số gốc: **xanh lá** là tăng, **đỏ** là giảm, **vàng** là giữ nguyên.
3. **Chỉnh sửa đội bóng → Transfer**:
   - Chọn CLB theo **Khu vực → Giải đấu → CLB**, có nút **Favourite** để lưu CLB yêu thích. Đội Classic và cầu thủ tự do nằm trong nhóm **Other**.
   - 3 thao tác, đều hỗ trợ **kéo & thả**: (1) chuyển cầu thủ đến đội khác, (2) chiêu mộ cầu thủ về đội mình (lọc theo tên, vị trí, chỉ số), (3) trao đổi cầu thủ giữa 2 CLB.
   - Tool kiểm tra quân số mỗi CLB (16 đến 40 cầu thủ, tối thiểu 1 GK) và giữ nguyên liên kết đội tuyển quốc gia.
4. **Xuất dữ liệu file save**:
   - Ghi `EDIT00000000` mới vào thư mục Save Game, đổi bản cũ thành `.bak` (giữ tối đa 3 bản gần nhất).
   - Có thể xuất kèm file JSON giao dịch (`273_transactions_*.json`) ra Desktop.
   - Sau khi xuất, **hãy mở game để nạp dữ liệu mới trước khi thay đổi tiếp theo**.
5. **Đồng bộ Website (API)**: xuất Master JSON 27.003 cầu thủ, cấu hình Link API và Token (mã hóa bằng Windows DPAPI), lấy lệnh từ web (`GET`) và báo hoàn thành (`POST`) sau khi xuất save.

## Thuật toán Update chỉ số

OVR và bảng trọng số vị trí lấy từ [pes21-player-rating](https://github.com/gvoze32/pes21-player-rating/tree/17efcb174e76c496927a47c3aa5f9b388159cfbe) (MIT).

- Luôn tính từ **bộ chỉ số ban đầu**, dựa trên vị trí đăng ký và phong cách chơi.
- Khoảng 60% điểm tăng vào chỉ số chính, khoảng 40% vào các chỉ số phụ đi kèm (ví dụ Finishing đi kèm Offensive Awareness, Kicking Power, Curl).
- Chỉ số không liên quan đến vị trí được giữ nguyên.
- Đưa OVR về giá trị ban đầu (ví dụ 67 → 70 → 67) sẽ khôi phục chính xác bộ chỉ số gốc.

## Cấu trúc mã nguồn

| Thành phần | Mục đích |
|---|---|
| `src/fl27/desktop.py` | Giao diện PySide6 |
| `src/fl27/studio.py` | Nạp dữ liệu, lưu save, xoay vòng `.bak` |
| `src/fl27/growth.py` | Thuật toán Update chỉ số |
| `src/fl27/transfers.py` | Transfer, trao đổi, quy tắc quân số |
| `src/fl27/web_sync.py` | Master JSON, client API, mã hóa token |
| `src/fl27/formats/edit.py`, `src/fl27/vendor/` | Đọc/ghi container EDIT và CPK |
| `tests/` | Kiểm thử tự động |

Xem thêm [tài liệu tương thích](docs/compatibility.md).

## Lưu ý an toàn

- Công cụ không sửa file gốc của game. Chỉ ghi `EDIT00000000` trong thư mục Save Game và luôn giữ bản `.bak`.
- Không đưa file game, file save hay dữ liệu trích xuất lên Git (đã có trong `.gitignore`).
