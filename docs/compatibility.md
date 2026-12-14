# P0 · SP Football Life 2027 PC, bản cài 27.1.2

## Bằng chứng từ máy thử

Save đầu vào là EDIT00000000 trong thư mục Documents mà Windows khai báo cho SPGAME/Football Life/2027/save. Tệp dài 10.997.575 byte, SHA-256 `0b96a7702aae5da5e2dcedca0ee2bec079c27d908dfc5847f677a059bc08dbb0`. Công cụ đọc bản sao và nhận được header loại EDIT, phiên bản SP Football Life 2027. Payload dài 10.995.800 byte, SHA-256 `df7925e02dfe073664ba138c33ea60cdb01ef7c6da48d402de11db003193ff1d`.

Đóng gói lại thu được toàn bộ tệp ban đầu giống từng byte. Đối chiếu thêm với một triển khai tham khảo, sử dụng cùng tham số FL27, cũng cho cùng payload và cùng tệp đóng gói. Bảng bản ghi chỉnh cầu thủ có số lượng 0; toàn vùng 30.000 slot là byte 0. Khi đọc lại Player.bin của data_s26272.cpk, ID 91818 là Adam Stejskal, GK Catching 82. Các bảng khác trong EDIT chưa được diễn giải.

## Thử tiếp trên hồ sơ độc lập

1. Giữ bản gốc của P0 ở `data/p0/baseline/EDIT00000000`. Chỉ dùng một **hồ sơ thử độc lập** đã xác nhận FL27 đọc/ghi vào thư mục save riêng. Một cách bố trí là tài khoản Windows thử có thư mục Documents riêng, với bản sao bộ save ban đầu. Kiểm tra đường dẫn thực tế của hồ sơ đó trước khi lưu. Tránh dùng chung Documents/OneDrive của hồ sơ chính.
2. Trong Edit mode của hồ sơ thử, kiểm tra GK Catching của Adam Stejskal là 82, ghi lại một cầu thủ đối chứng, chỉ chỉnh GK Catching thành 83, lưu và thoát game. Sao chép EDIT00000000 vừa được game tạo ra làm mẫu.
3. Từ thư mục dự án, với Python 3.12 và NumPy đã cài, chạy `python tools/probe_edit.py data/p0/baseline/EDIT00000000 --sample "đường-dẫn-tới-mẫu-83"`. Mỗi lần chạy xuất một thư mục mới dưới `data/p0/`. Chạy không kèm `--sample` để chỉ kiểm tra round-trip trên save chưa có bản ghi. Nếu gặp chỉ số, ID, số lượng hoặc cờ khác dự kiến, giữ lại mẫu để phân tích.
4. Công cụ chỉ tạo cặp thử nếu mẫu có một bản ghi Stejskal với đủ 25 giá trị đối chứng (GK Catching = 83). Bản 83 dùng bản ghi đầy đủ do game tạo; các phần còn lại lấy từ baseline. Bản 82 sau đó giữ bản ghi và hoàn lại chỉ số. Bản `original/` khôi phục nguyên tệp và cả trạng thái không có override. Báo cáo lưu hash và số byte payload của mẫu khác bản dựng lại ngoài bản ghi đã chép.
5. Khi game đã đóng, lần lượt đặt bản 83 và 82 vào **hồ sơ thử**, nạp lại từng lần. Ghi nhận ảnh, 24 chỉ số còn lại, cầu thủ đối chứng và thông báo nếu game từ chối. P0 chỉ đạt khi cả hai lần nạp đều đúng. Kết quả thực tế cho cặp tệp sửa trực tiếp được ghi bên dưới.

## Nguồn đối chiếu

- Thuật toán container và xử lý block lẻ, pesXdecrypter commit 2214f035, Unlicense. [Mã nguồn](https://github.com/the4chancup/pesXdecrypter/tree/2214f035600eb317d089d93c0bcb5b078f8e9eb8)
- Tham số FL27 từ pes21-ml-editor commit 916d054c, Apache-2.0. [Mô tả định dạng](https://github.com/felipemikeias/pes21-ml-editor/blob/916d054c7e11cc412a1e460bbba69195c346da3b/docs/SAVE_FORMAT.md)
- Độ dài bản ghi, count, ID và ánh xạ chỉ số EDIT từ pes21-player-rating commit 17efcb17, MIT. [Bảng mô tả](https://github.com/gvoze32/pes21-player-rating/blob/17efcb174e76c496927a47c3aa5f9b388159cfbe/docs/FORMULA.md)
- Kiểm tra chéo container và cờ chỉnh thuộc tính với pes21-editor commit 7c7c2454. Module pes21crypt.py ghi nguồn thuật toán Unlicense. Chưa xác lập giấy phép phân phối cho toàn bộ repo; chỉ dùng làm tham chiếu thử nghiệm cục bộ. [Nguồn tham khảo](https://github.com/FedericoTito21/pes21-editor/tree/7c7c2454cc7cf0b92a240af0cb3289521f5893d5)

## Kết quả trong game ngày 07/12/2026

Người dùng xác nhận GK Catching của Adam Stejskal thay đổi theo hai file save đã nạp trong FL27 27.1.2. Hai tệp thuộc lần thử run-kg6vsfgj. Bản 82 do công cụ sửa từ bản ghi có sẵn có SHA-256 66f1f85b8b8c455f2a854d0b09123b686dd52237302b0270ca1455e885cdfff9. Bản 83 do game lưu có SHA-256 4e609b2db4d69ef4cb2579cec2aaf35270f92f451641e4fe567682a2446fd940. Cặp này khác đúng một bit. Phép thử trong game cho trường này đã đạt. Chưa có quan sát riêng về cầu thủ đối chứng hoặc thử trong game với bản ghi mới do công cụ dựng.