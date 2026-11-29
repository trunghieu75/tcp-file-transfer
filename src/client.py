import argparse
import socket
import tempfile
import time
from pathlib import Path

if __package__:
    from . import protocol
else:
    import protocol

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = protocol.DEFAULT_PORT
DEFAULT_DOWNLOAD_DIR = Path("downloads")
DEFAULT_TIMEOUT = 30.0
MAX_FILE_SIZE = 100 * 1024 * 1024  


def format_bytes(number):
    value = float(number)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def make_progress_callback(label):
    started = time.monotonic()
    last_width = 0

    def show_progress(done, total):
        nonlocal last_width
        elapsed = max(time.monotonic() - started, 0.000001)
        percent = 100.0 if total == 0 else done * 100.0 / total
        speed = 0.0 if total == 0 else done / elapsed
        message = (
            f"{label}: {percent:6.2f}% "
            f"({format_bytes(done)}/{format_bytes(total)}) "
            f"| {format_bytes(speed)}/s"
        )
        print("\r" + message + " " * max(0, last_width - len(message)),
              end="", flush=True)
        last_width = len(message)
        if done >= total:
            print()

    return show_progress


def validate_chunk_size(chunk_size):
    return protocol.validate_chunk_size(chunk_size)


def connect_to_server(host, port, timeout):
    print(f"\nDang ket noi toi {host}:{port} ...")
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)
    print("Da ket noi Server.")
    return sock


def close_socket(sock):
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


def receive_server_response(sock):
    response = protocol.recv_json(sock)
    if not isinstance(response, dict):
        raise protocol.ProtocolError("Phan hoi tu Server khong phai JSON object.")
    return response


def print_server_error(response, default_message="Server tu choi yeu cau."):
    print(f"[LOI] {response.get('message') or default_message}")


def upload_file(sock, source_text, chunk_size=protocol.DEFAULT_CHUNK_SIZE):
    validate_chunk_size(chunk_size)
    source_path = Path(source_text).expanduser()
    if not source_path.exists():
        print("[LOI] Khong tim thay file can upload.")
        return False
    if not source_path.is_file():
        print("[LOI] Duong dan upload khong phai la mot file.")
        return False

    filename = source_path.name
    if not protocol.is_valid_filename(filename):
        print("[LOI] Ten file khong hop le theo PROTOCOL.md.")
        return False
    try:
        file_size = source_path.stat().st_size
    except OSError as error:
        print(f"[LOI] Khong doc duoc thong tin file: {error}")
        return False
    if not protocol.is_valid_size(file_size, MAX_FILE_SIZE):
        print(f"[LOI] Kich thuoc file khong hop le hoac vuot {format_bytes(MAX_FILE_SIZE)}.")
        return False
    try:
        expected_hash = protocol.sha256_file(source_path, chunk_size)
    except OSError as error:
        print(f"[LOI] Khong the doc file de tinh SHA-256: {error}")
        return False

    print(f"\nBat dau Upload: {filename}")
    print(f"Dung luong: {format_bytes(file_size)}")
    print(f"SHA-256: {expected_hash}")
    protocol.send_json(sock, {
        "action": "UPLOAD",
        "filename": filename,
        "size": file_size,
        "sha256": expected_hash,
    })

    # Khong gui byte file truoc khi nhan READY.
    response = receive_server_response(sock)
    status = response.get("status")
    if status == protocol.STATUS_ERROR:
        print_server_error(response, "Server khong chap nhan Upload.")
        return False
    if status != protocol.STATUS_READY:
        raise protocol.ProtocolError(
            f"Phan hoi Upload khong hop le: mong doi READY, nhan {status!r}"
        )

    # Gui dung size byte; khong chen JSON vao giua luong du lieu file.
    sent_hash = protocol.send_file(
        sock, source_path, size=file_size, chunk_size=chunk_size,
        progress=make_progress_callback("Dang Upload"),
    )

    # Luon doc response cuoi de giu dong bo giao thuc.
    response = receive_server_response(sock)
    status = response.get("status")
    if sent_hash != expected_hash:
        print("[LOI] Noi dung file thay doi trong luc Upload.")
        if status == protocol.STATUS_ERROR:
            print_server_error(response, "Server tu choi file co checksum khong khop.")
        elif status == protocol.STATUS_SUCCESS:
            raise protocol.ProtocolError(
                "Server bao Upload thanh cong du checksum du lieu gui da thay doi."
            )
        return False
    if status == protocol.STATUS_SUCCESS:
        print("[THANH CONG] Upload hoan tat.")
        if "size" in response:
            print(f"Server da nhan: {format_bytes(response['size'])}")
        if "sha256" in response:
            print(f"SHA-256 Server: {response['sha256']}")
        return True
    if status == protocol.STATUS_ERROR:
        print_server_error(response, "Upload that bai.")
        return False
    raise protocol.ProtocolError(f"Phan hoi ket thuc Upload khong hop le: {response!r}")


def prepare_download_destination(download_dir, filename):
    download_dir = Path(download_dir).expanduser()
    download_dir.mkdir(parents=True, exist_ok=True)
    destination = download_dir / filename
    if destination.exists():
        raise FileExistsError(f"File dich da ton tai: {destination}")
    # Kiem tra quyen ghi truoc khi chap nhan nhan luong byte file.
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".client_write_test_", suffix=".tmp",
        dir=download_dir, delete=True,
    ):
        pass
    return destination


def download_file(sock, filename, download_dir=DEFAULT_DOWNLOAD_DIR,
                  chunk_size=protocol.DEFAULT_CHUNK_SIZE):
    validate_chunk_size(chunk_size)
    if not protocol.is_valid_filename(filename):
        print("[LOI] Ten file khong hop le theo PROTOCOL.md.")
        return False

    print(f"\nDang yeu cau Download: {filename}")
    protocol.send_json(sock, {"action": "DOWNLOAD", "filename": filename})
    metadata = receive_server_response(sock)
    status = metadata.get("status")
    if status == protocol.STATUS_ERROR:
        print_server_error(metadata, "Server khong tim thay hoac tu choi file.")
        return False
    if status != protocol.STATUS_READY:
        raise protocol.ProtocolError(
            f"Metadata Download khong hop le: mong doi READY, nhan {status!r}"
        )

    remote_filename = metadata.get("filename")
    file_size = metadata.get("size")
    expected_hash = metadata.get("sha256")
    if remote_filename != filename or not protocol.is_valid_filename(remote_filename):
        protocol.send_json(sock, protocol.error_message("Invalid filename metadata"))
        raise protocol.ProtocolError("Ten file trong metadata khong hop le/khong khop request.")
    if not protocol.is_valid_size(file_size, MAX_FILE_SIZE):
        protocol.send_json(sock, protocol.error_message("Invalid file size"))
        raise protocol.ProtocolError("Kich thuoc file Server cong bo khong hop le.")
    if not protocol.is_valid_sha256(expected_hash):
        protocol.send_json(sock, protocol.error_message("Invalid SHA-256 metadata"))
        raise protocol.ProtocolError("SHA-256 Server cong bo khong hop le.")

    try:
        destination = prepare_download_destination(download_dir, remote_filename)
    except OSError as error:
        # Theo Protocol: khong the luu thi phai gui ERROR, khong gui READY.
        protocol.send_json(sock, protocol.error_message("Cannot save file"))
        print(f"[LOI] Khong the chuan bi noi luu file: {error}")
        return False

    print(f"Dung luong: {format_bytes(file_size)}")
    print(f"SHA-256 Server cong bo: {expected_hash}")
    print(f"Noi luu: {destination}")
    protocol.send_json(sock, {"status": protocol.STATUS_READY})

    try:
        actual_hash = protocol.recv_verified_file(
            sock, destination, file_size, expected_hash,
            chunk_size=chunk_size,
            progress=make_progress_callback("Dang Download"),
        )
    except protocol.ChecksumMismatch as error:
        # Da nhan du size byte; co the gui ERROR ma khong lam lech luong TCP.
        protocol.send_json(sock, protocol.error_message("Checksum mismatch"))
        print(f"[LOI] Kiem tra SHA-256 that bai: {error}")
        return False
    except FileExistsError as error:
        # Du lieu da nhan du; file dich vua duoc tao boi tien trinh khac.
        protocol.send_json(sock, protocol.error_message("Cannot save file"))
        print(f"[LOI] Khong the cong bo file vi dich da ton tai: {error}")
        return False
    # Neu mat ket noi/timeout/loi ghi file giua luong byte, de caller dong socket.
    # Khong gui JSON chen vao giua du lieu file.

    protocol.send_json(sock, {
        "status": protocol.STATUS_SUCCESS,
        "message": "Download completed",
    })
    print("[THANH CONG] Download hoan tat.")
    print(f"Da luu tai: {destination}")
    print(f"SHA-256 thuc te: {actual_hash}")
    return True


def print_menu():
    print("\n" + "=" * 48)
    print("       TCP FILE TRANSFER CLIENT - ET4230")
    print("=" * 48)
    print("1. Upload file len Server")
    print("2. Download file tu Server")
    print("3. Thong tin ket noi")
    print("0. Thoat")
    print("-" * 48)


def run_client(args):
    try:
        while True:
            print_menu()
            choice = input("Lua chon cua ban: ").strip()

            if choice == "0":
                print("Da thoat Client.")
                break

            if choice == "3":
                print(f"Server: {args.host}:{args.port}")
                print(f"Chunk size: {args.chunk_size} byte")
                print(f"Download directory: {Path(args.download_dir).expanduser()}")
                print(f"Timeout: {args.timeout} giay")
                print("Moi thao tac Upload/Download se tao mot ket noi TCP moi.")
                continue

            if choice not in ("1", "2"):
                print("[LOI] Lua chon khong hop le.")
                continue

            # Lay va kiem tra dau vao local truoc khi tao ket noi.
            if choice == "1":
                source = input("Nhap duong dan file can Upload: ").strip().strip('"')
                source_path = Path(source).expanduser()
                if not source_path.exists():
                    print("[LOI] Khong tim thay file can upload.")
                    continue
                if not source_path.is_file():
                    print("[LOI] Duong dan upload khong phai la mot file.")
                    continue
            else:
                filename = input("Nhap ten file can Download: ").strip()
                if not protocol.is_valid_filename(filename):
                    print("[LOI] Ten file khong hop le theo PROTOCOL.md.")
                    continue

            # Luon tao socket moi cho moi giao dich. Khong dung lai socket
            # co the da bi Server dong trong luc Client dang cho tai menu.
            sock = None
            try:
                sock = connect_to_server(args.host, args.port, args.timeout)
                if choice == "1":
                    upload_file(sock, source, args.chunk_size)
                else:
                    download_file(sock, filename, args.download_dir, args.chunk_size)
            except (protocol.ProtocolError, protocol.ConnectionClosed,
                    ConnectionError, TimeoutError, OSError) as error:
                print(f"\n[LOI KET NOI/GIAO THUC] {error}")
                print("Giao dich nay da dung; ket noi se duoc dong va tao moi o lan thao tac tiep theo.")
            finally:
                # Dong ca khi thanh cong, Server tu choi file, hoac gap loi.
                # Lan Upload/Download tiep theo se tao mot TCP connection moi.
                close_socket(sock)
    except (EOFError, KeyboardInterrupt):
        print("\nClient da dung.")


def parse_args():
    parser = argparse.ArgumentParser(description="TCP File Transfer Client - ET4230 De tai 13")
    parser.add_argument("--host", default=DEFAULT_HOST,
                        help="Dia chi IP/hostname cua Server (mac dinh: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"Cong TCP cua Server (mac dinh: {DEFAULT_PORT})")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help="Socket timeout tinh bang giay (mac dinh: 30)")
    parser.add_argument("--chunk-size", type=int, default=protocol.DEFAULT_CHUNK_SIZE,
                        help="Kich thuoc chunk byte; dung de benchmark (mac dinh: 4096)")
    parser.add_argument("--download-dir", type=Path, default=DEFAULT_DOWNLOAD_DIR,
                        help="Thu muc luu file Download (mac dinh: downloads)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port phai nam trong khoang 1..65535")
    if args.timeout <= 0:
        parser.error("--timeout phai lon hon 0")
    try:
        validate_chunk_size(args.chunk_size)
    except ValueError as error:
        parser.error(str(error))
    return args


if __name__ == "__main__":
    run_client(parse_args())
