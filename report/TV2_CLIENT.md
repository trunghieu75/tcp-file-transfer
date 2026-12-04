# PHẦN 2. THIẾT KẾ VÀ TRIỂN KHAI TCP CLIENT

## 1. Tổng quan nhiệm vụ

Thành viên 2 phụ trách xây dựng chương trình TCP Client cho hệ thống
truyền tải tệp tin giữa Client và Server. Chương trình cung cấp hai chức
năng chính: Upload (tải tệp lên Server) và Download (tải tệp từ Server
về máy Client).

Client được xây dựng bằng Python, sử dụng TCP để thiết lập kết nối và
trao đổi dữ liệu. Chương trình sử dụng các hàm giao thức dùng chung
trong `src/protocol.py` do thành viên 3 xây dựng.

### 1.1. Phạm vi công việc

  -----------------------------------------------------------------------
  STT                     Nhiệm vụ                Nội dung
  ----------------------- ----------------------- -----------------------
  1                       Kết nối                 Kết nối TCP tới Server
                                                  bằng IP và cổng cấu
                                                  hình

  2                       Giao diện               Menu lựa chọn chức năng

  3                       Upload                  Gửi yêu cầu, nhận READY
                                                  và truyền tệp

  4                       Download                Gửi yêu cầu, nhận
                                                  metadata và tải tệp

  5                       Truyền dữ liệu          Truyền/nhận theo chunk
                                                  thông qua module dùng
                                                  chung

  6                       Tiến trình              Hiển thị phần trăm,
                                                  dung lượng và tốc độ

  7                       Toàn vẹn dữ liệu        Kiểm tra SHA-256

  8                       Xử lý lỗi               Kiểm tra đầu vào, phản
                                                  hồi và lỗi kết nối

  9                       Kiểm thử                Kiểm tra Client và khả
                                                  năng phối hợp các
                                                  module
  -----------------------------------------------------------------------

## 2. Thiết kế chương trình TCP Client

### 2.1. Công nghệ sử dụng

  -----------------------------------------------------------------------
  Thành phần              Công nghệ               Vai trò
  ----------------------- ----------------------- -----------------------
  Ngôn ngữ                Python                  Xây dựng Client

  Giao thức truyền tải    TCP                     Truyền dữ liệu giữa
                                                  Client và Server

  Quản lý kết nối         `socket`                Thiết lập và quản lý
                                                  socket

  Xử lý đường dẫn         `pathlib`               Kiểm tra và thao tác
                                                  với tệp

  Kiểm tra toàn vẹn       SHA-256                 Phát hiện dữ liệu sai
                                                  lệch

  Giao thức ứng dụng      JSON và dữ liệu nhị     Trao đổi điều khiển và
                          phân                    dữ liệu tệp
  -----------------------------------------------------------------------

### 2.2. Cấu trúc chương trình

  ----------------------------------------------------------------------------------
  Nhóm chức năng          Hàm tiêu biểu                      Nhiệm vụ
  ----------------------- ---------------------------------- -----------------------
  Kết nối                 `connect_to_server()`              Thiết lập kết nối tới
                                                             Server

  Đóng kết nối            `close_socket()`                   Giải phóng socket

  Nhận phản hồi           `receive_server_response()`        Nhận và kiểm tra JSON

  Upload                  `upload_file()`                    Thực hiện tải tệp lên

  Download                `download_file()`                  Thực hiện tải tệp về

  Chuẩn bị nơi lưu        `prepare_download_destination()`   Kiểm tra thư mục và tệp
                                                             đích

  Tiến trình              `make_progress_callback()`         Hiển thị tiến độ truyền

  Menu                    `print_menu()`                     Hiển thị lựa chọn

  Điều khiển              `run_client()`                     Điều phối hoạt động
                                                             Client
  ----------------------------------------------------------------------------------

Chương trình được chia thành các hàm riêng biệt để thuận tiện bảo trì,
kiểm thử và mở rộng. Các thao tác đóng khung thông điệp và truyền nhận
dữ liệu được sử dụng từ `protocol.py`, tránh triển khai trùng lặp.

### 2.3. Giao diện chương trình

  Lựa chọn   Chức năng
  ---------- ----------------------------------------
  1          Upload file lên Server
  2          Download file từ Server
  3          Hiển thị thông tin kết nối và cấu hình
  0          Thoát chương trình

Người dùng có thể cấu hình địa chỉ Server, cổng TCP, timeout, kích thước
chunk và thư mục lưu Download thông qua tham số dòng lệnh.

## 3. Triển khai chức năng Upload

### 3.1. Mục đích

Upload cho phép Client gửi một tệp từ máy người dùng lên Server. Trước
khi truyền, Client kiểm tra thông tin tệp và tính SHA-256 để phục vụ xác
minh tính toàn vẹn.

### 3.2. Quy trình thực hiện

1.  Người dùng chọn Upload và nhập đường dẫn tệp.
2.  Client kiểm tra tệp có tồn tại, có phải tệp thông thường, tên và
    kích thước có hợp lệ hay không.
3.  Client tính SHA-256 của tệp nguồn.
4.  Client gửi JSON gồm `action: UPLOAD`, `filename`, `size` và
    `sha256`.
5.  Client chờ phản hồi từ Server.
6.  Khi nhận `READY`, Client truyền dữ liệu tệp theo từng chunk.
7.  Sau khi gửi đủ số byte đã khai báo, Client chờ phản hồi cuối.
8.  Nếu nhận `SUCCESS`, Client thông báo hoàn tất; nếu nhận `ERROR`,
    Client hiển thị nội dung lỗi.

### 3.3. Trao đổi thông điệp Upload

  Thứ tự   Bên gửi           Nội dung
  -------- ----------------- -----------------------------------------------
  1        Client → Server   Yêu cầu UPLOAD kèm tên, kích thước và SHA-256
  2        Server → Client   READY hoặc ERROR
  3        Client → Server   Dữ liệu tệp theo chunk
  4        Server → Client   SUCCESS hoặc ERROR

Client chỉ gửi dữ liệu tệp sau khi nhận được `READY`, bảo đảm hai phía
thống nhất trạng thái giao dịch.

## 4. Triển khai chức năng Download

### 4.1. Mục đích

Download cho phép người dùng yêu cầu Server gửi một tệp về máy Client.
Client tiếp nhận metadata, chuẩn bị vị trí lưu và kiểm tra tính toàn vẹn
sau khi nhận dữ liệu.

### 4.2. Quy trình thực hiện

1.  Người dùng chọn Download và nhập tên tệp.
2.  Client kiểm tra tính hợp lệ của tên tệp.
3.  Client gửi JSON gồm `action: DOWNLOAD` và tên tệp.
4.  Server phản hồi metadata gồm tên, kích thước và SHA-256.
5.  Client kiểm tra metadata.
6.  Client kiểm tra thư mục đích, quyền ghi và việc tệp đích đã tồn tại
    hay chưa.
7.  Nếu có thể lưu tệp, Client gửi `READY`.
8.  Client nhận dữ liệu theo chunk và ghi xuống ổ đĩa.
9.  Sau khi nhận đủ số byte, Client kiểm tra SHA-256.
10. Nếu hợp lệ, Client gửi `SUCCESS`; nếu có sai lệch, Client gửi
    `ERROR`.

### 4.3. Trao đổi thông điệp Download

  Thứ tự   Bên gửi           Nội dung
  -------- ----------------- ---------------------------------
  1        Client → Server   Yêu cầu DOWNLOAD kèm tên tệp
  2        Server → Client   READY kèm metadata
  3        Client → Server   READY xác nhận đã chuẩn bị nhận
  4        Server → Client   Dữ liệu tệp theo chunk
  5        Client → Server   SUCCESS hoặc ERROR sau kiểm tra

Client chỉ xác nhận sẵn sàng nhận dữ liệu sau khi kiểm tra metadata và
chuẩn bị thành công vị trí lưu. Giao dịch chỉ được xác nhận hoàn tất sau
khi kiểm tra SHA-256 thành công.

## 5. Truyền dữ liệu và kiểm tra tính toàn vẹn

### 5.1. Truyền dữ liệu theo chunk

TCP cung cấp luồng byte liên tục, không tự duy trì ranh giới thông điệp
ứng dụng. Vì vậy, hệ thống sử dụng cơ chế đóng khung thông điệp điều
khiển và xác định kích thước dữ liệu tệp cần truyền.

Thông điệp điều khiển sử dụng JSON UTF-8 với tiền tố độ dài 4 byte theo
thứ tự big-endian. Dữ liệu tệp được truyền trực tiếp dưới dạng byte nhị
phân.

Kích thước chunk mặc định là 4096 byte. Đây là đơn vị đọc/ghi dữ liệu
của chương trình, không phải kích thước cố định của một gói TCP.

  -----------------------------------------------------------------------
  Tiêu chí                Truyền toàn bộ tệp      Truyền theo chunk
                          trong một lần xử lý     
  ----------------------- ----------------------- -----------------------
  Cách xử lý              Xử lý lượng dữ liệu lớn Chia dữ liệu thành phần
                                                  nhỏ

  Bộ nhớ                  Có thể cần nhiều bộ nhớ Xử lý từng phần

  Theo dõi tiến trình     Khó cập nhật liên tục   Dễ cập nhật sau mỗi
                                                  chunk

  Tệp lớn                 Kém linh hoạt           Phù hợp hơn

  Kiểm soát dữ liệu       Khó theo dõi từng phần  Dễ theo dõi số byte đã
                                                  truyền
  -----------------------------------------------------------------------

Client sử dụng `send_file()` và `recv_verified_file()` trong module giao
thức dùng chung để truyền và nhận dữ liệu.

### 5.2. Kiểm tra SHA-256

-   Khi Upload, Client tính SHA-256 của tệp nguồn và gửi kèm yêu cầu.
-   Khi Download, Client sử dụng SHA-256 do Server cung cấp để kiểm tra
    dữ liệu nhận được.
-   Nếu mã băm thực tế không khớp mã băm mong đợi, Client không xác nhận
    giao dịch thành công.

SHA-256 giúp phát hiện dữ liệu bị thay đổi hoặc sai lệch trong quá trình
truyền tải.

### 5.3. Hiển thị tiến trình

Client hiển thị phần trăm dữ liệu đã truyền, dung lượng đã truyền, tổng
dung lượng tệp và tốc độ truyền ước tính trong cả hai chiều Upload và
Download.

## 6. Xử lý lỗi và đảm bảo hoạt động

  Trường hợp                             Cách xử lý của Client
  -------------------------------------- ------------------------------------
  Không tìm thấy tệp Upload              Thông báo lỗi và không truyền
  Đường dẫn không phải tệp               Từ chối Upload
  Tên tệp không hợp lệ                   Từ chối yêu cầu hoặc metadata
  Kích thước không hợp lệ                Không truyền dữ liệu
  Server trả về ERROR                    Hiển thị nội dung lỗi
  Phản hồi sai trạng thái mong đợi       Phát sinh lỗi giao thức
  Không chuẩn bị được thư mục Download   Gửi ERROR, không gửi READY
  Tệp đích đã tồn tại                    Không ghi đè tệp
  SHA-256 không khớp                     Không xác nhận Download thành công
  Mất kết nối hoặc timeout               Thông báo lỗi và đóng socket

Client sử dụng timeout cho thao tác kết nối và trao đổi dữ liệu. Khi
phát hiện lỗi kết nối hoặc lỗi giao thức, chương trình đóng socket hiện
tại để tránh tiếp tục sử dụng luồng dữ liệu không còn đồng bộ.

## 7. Kiểm thử chức năng TCP Client

### 7.1. Các trường hợp kiểm thử

  -----------------------------------------------------------------------
  STT               Trường hợp kiểm   Mục tiêu          Kết quả chạy thử
                    thử                                 
  ----------------- ----------------- ----------------- -----------------
  1                 Kết nối tới       Kiểm tra thiết    Thành công
                    Server            lập TCP           

  2                 Upload tệp hợp lệ Kiểm tra quy      Thành công
                                      trình Upload      

  3                 Upload tệp lớn    Kiểm tra truyền   Thành công
                    hơn 4096 byte     nhiều chunk       

  4                 Upload tệp không  Kiểm tra đường    Client thông báo
                    tồn tại           dẫn sai           lỗi phù hợp

  5                 Download tệp hợp  Kiểm tra nhận và  Thành công
                    lệ                lưu tệp           

  6                 Kiểm tra SHA-256  Đối chiếu tính    Đạt theo kết quả
                                      toàn vẹn          kiểm tra

  7                 Hiển thị tiến     Kiểm tra phần     Hoạt động
                    trình             trăm, dung lượng  
                                      và tốc độ         

  8                 Xử lý phản hồi    Kiểm tra READY,   Hoạt động theo
                    Server            SUCCESS và ERROR  quy trình

  9                 Kết thúc chương   Kiểm tra giải     Hoạt động
                    trình             phóng kết nối     
  -----------------------------------------------------------------------

### 7.2. Đánh giá kết quả

Qua quá trình chạy thử, các chức năng chính của TCP Client hoạt động
theo thiết kế. Client có thể gửi yêu cầu, phối hợp với Server để thực
hiện Upload và Download, đồng thời sử dụng module giao thức chung để
truyền dữ liệu và kiểm tra tính toàn vẹn.

Các trường hợp đầu vào không hợp lệ được phát hiện và thông báo thay vì
tiếp tục thực hiện giao dịch không phù hợp. Tệp có dung lượng lớn hơn
kích thước chunk mặc định cũng đã được kiểm tra, cho thấy cơ chế chia
nhỏ dữ liệu hoạt động qua nhiều lần đọc và ghi.

## 8. Đánh giá mức độ hoàn thiện khi tích hợp với các thành viên khác

Bảng dưới đây đánh giá định tính mức độ phối hợp giữa các phần việc dựa
trên quá trình chạy thử. Đây không phải tỷ lệ phần trăm đo bằng
benchmark.

  -----------------------------------------------------------------------
  Thành viên        Phần phụ trách    Nội dung phối hợp Đánh giá
                                      với Client        
  ----------------- ----------------- ----------------- -----------------
  TV1               TCP Server        Tiếp nhận yêu     Hoàn thành theo
                                      cầu, xử lý        các giao dịch
                                      Upload/Download   Upload/Download
                                      và phản hồi trạng đã chạy thử thành
                                      thái              công

  TV2               TCP Client        Gửi yêu cầu,      Hoàn thành các
                                      truyền nhận tệp,  chức năng chính
                                      hiển thị tiến     theo kết quả kiểm
                                      trình và xử lý    thử
                                      lỗi               

  TV3               Protocol &        Module            Đã tích hợp và sử
                    Integrity         `protocol.py`,    dụng được trong
                                      JSON framing,     giao dịch truyền
                                      truyền chunk và   tệp
                                      SHA-256           

  TV4               Concurrency &     Quản lý kết nối,  Client có cơ chế
                    Reliability       nhiều Client và   xử lý lỗi; khả
                                      độ tin cậy        năng đồng thời
                                                        cần bài thử nhiều
                                                        Client riêng

  TV5               Benchmark &       Đo tốc độ, thời   Client cung cấp
                    Performance       gian, tỷ lệ thành tham số chunk
                                      công và ảnh hưởng size và thông tin
                                      chunk size        tiến trình; số
                                                        liệu benchmark
                                                        thuộc TV5
  -----------------------------------------------------------------------

### 8.1. Đánh giá theo nhóm chức năng tích hợp

  -----------------------------------------------------------------------
  Nhóm chức năng          Thành phần liên quan    Kết quả
  ----------------------- ----------------------- -----------------------
  Thiết lập kết nối TCP   TV1, TV2, TV4           Hoạt động trong quá
                                                  trình chạy thử

  Trao đổi thông điệp     TV1, TV2, TV3           Trao đổi được thông
  điều khiển                                      điệp theo giao thức

  Upload file             TV1, TV2, TV3           Hoạt động thành công

  Download file           TV1, TV2, TV3           Hoạt động thành công

  Truyền dữ liệu theo     TV2, TV3                Hoạt động với tệp lớn
  chunk                                           hơn 4096 byte

  Kiểm tra SHA-256        TV1, TV2, TV3           Được tích hợp vào quy
                                                  trình truyền nhận

  Xử lý lỗi và kết nối    TV1, TV2, TV4           Có cơ chế phát hiện và
                                                  xử lý lỗi ở Client

  Nhiều Client đồng thời  TV1, TV4                Cần căn cứ bài kiểm thử
                                                  đồng thời riêng để kết
                                                  luận đầy đủ

  Đo hiệu năng            TV5                     Cần sử dụng kết quả
                                                  benchmark để đánh giá
                                                  định lượng
  -----------------------------------------------------------------------

### 8.2. Nhận xét tổng thể

Qua các lần chạy thử, những chức năng cốt lõi của hệ thống truyền tải
tệp đã được tích hợp và vận hành theo mục tiêu đề ra. Client có thể phối
hợp với Server để thực hiện cả hai chiều truyền dữ liệu, sử dụng chung
giao thức ứng dụng và kiểm tra tính toàn vẹn bằng SHA-256.

Các module có sự phân chia trách nhiệm: Client đảm nhiệm tương tác với
người dùng và điều phối giao dịch; Server xử lý yêu cầu và dữ liệu;
Protocol cung cấp hàm dùng chung; Concurrency hỗ trợ quản lý kết nối;
Benchmark phụ trách đánh giá hiệu năng.

Nhìn chung, hệ thống đạt mức hoàn thiện tốt đối với các chức năng truyền
tải tệp cơ bản theo kết quả chạy thử hiện tại. Để đánh giá toàn diện
hơn, cần tổng hợp kết quả kiểm thử nhiều Client đồng thời và số liệu
benchmark từ thành viên phụ trách.

## 9. Kết luận

Trong phạm vi nhiệm vụ được phân công, thành viên 2 đã xây dựng TCP
Client với hai chức năng chính là Upload và Download. Chương trình hỗ
trợ kiểm tra thông tin tệp, trao đổi thông điệp điều khiển với Server,
truyền dữ liệu theo chunk, hiển thị tiến trình và kiểm tra tính toàn vẹn
bằng SHA-256.

Việc sử dụng module giao thức chung giúp Client thống nhất với Server về
định dạng thông điệp và quy trình truyền nhận dữ liệu, đồng thời hạn chế
triển khai trùng lặp các chức năng thuộc phạm vi thành viên 3.

Qua quá trình chạy thử, các chức năng chính của Client hoạt động theo
thiết kế và có khả năng phối hợp với các thành phần khác trong hệ thống.
Đây là cơ sở để tiếp tục hoàn thiện chương trình, thực hiện kiểm thử mở
rộng và đánh giá hiệu năng tổng thể.

### Tài liệu và module liên quan

-   `src/client.py`: Chương trình TCP Client.
-   `src/protocol.py`: Module giao thức và các hàm truyền nhận dữ liệu
    dùng chung.
-   `src/server.py`: Chương trình TCP Server.
-   `PROTOCOL.md`: Đặc tả giao thức ứng dụng.
-   `tests/test_protocol.py`: Kiểm thử các hàm giao thức dùng chung.
