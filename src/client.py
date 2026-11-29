import argparse
import os
import select
import socket
import tempfile
import time
from pathlib import Path

if __package__:
    from . import protocol, server
else:
    import protocol
    import server

DEFAULT_HOST = server.HOST
DEFAULT_PORT = protocol.DEFAULT_PORT
DEFAULT_DOWNLOAD_DIR = Path("downloads")
DEFAULT_TIMEOUT = 30.0
MAX_FILE_SIZE = server.MAX_FILE_SIZE


def format_bytes(number):
    """Doi so byte thanh don vi de doc."""
    value = float(number)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def make_progress_callback(label):
    """Tao callback progress(done, total) de hien thi tien do truyen file."""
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
    print(f"[ERROR] {response.get('message') or default_message}")


def upload_file(sock, source_text, chunk_size=protocol.DEFAULT_CHUNK_SIZE):
    """Upload theo handshake UPLOAD trong PROTOCOL.md."""
    validate_chunk_size(chunk_size)
    source_path = Path(source_text).expanduser()
    if not source_path.exists():
        print("[ERROR] Khong tim thay file can upload.")
        return False
    if not source_path.is_file():
        print("[ERROR] Duong dan upload khong phai la mot file.")
        return False

    filename = source_path.name
    if not protocol.is_valid_filename(filename):
        print("[ERROR] Ten file khong hop le theo PROTOCOL.md.")
        return False
    try:
        file_size = source_path.stat().st_size
    except OSError as error:
        print(f"[ERROR] Khong doc duoc thong tin file: {error}")
        return False
    if not protocol.is_valid_size(file_size, MAX_FILE_SIZE):
        print(f"[ERROR] Kich thuoc file khong hop le hoac vuot {format_bytes(MAX_FILE_SIZE)}.")
        return False
    try:
        expected_hash = protocol.sha256_file(source_path, chunk_size)
    except OSError as error:
        print(f"[ERROR] Khong the doc file de tinh SHA-256: {error}")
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
        print("[ERROR] Noi dung file thay doi trong luc Upload.")
        if status == protocol.STATUS_ERROR:
            print_server_error(response, "Server tu choi file co checksum khong khop.")
        elif status == protocol.STATUS_SUCCESS:
            raise protocol.ProtocolError(
                "Server bao Upload thanh cong du checksum du lieu gui da thay doi."
            )
        return False
    if status == protocol.STATUS_SUCCESS:
        print("[SUCCESS] Upload hoan tat.")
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
    """Tao/kiem tra thu muc dich truoc khi Client gui READY cho Server."""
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


def make_temporary_download_path(download_dir):
    """Tao ten file tam duy nhat trong cung thu muc voi file dich."""
    fd, temporary_name = tempfile.mkstemp(
        prefix=".client_download_", suffix=".part", dir=download_dir
    )
    os.close(fd)
    os.unlink(temporary_name)
    return Path(temporary_name)


def publish_download_without_overwrite(temporary_path, destination):
    """Cong bo file bang hard link nguyen tu, khong ghi de dich da ton tai."""
    # os.link() tao ten dich moi va that bai neu ten do da ton tai.
    # Hai file nam cung thu muc nen cung nam tren mot filesystem.
    os.link(temporary_path, destination)
    temporary_path.unlink()


def download_file(sock, filename, download_dir=DEFAULT_DOWNLOAD_DIR,
                  chunk_size=protocol.DEFAULT_CHUNK_SIZE):
    """Download theo handshake DOWNLOAD; file chi duoc cong bo sau SHA-256."""
    validate_chunk_size(chunk_size)
    if not protocol.is_valid_filename(filename):
        print("[ERROR] Ten file khong hop le theo PROTOCOL.md.")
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
        print(f"[ERROR] Khong the chuan bi noi luu file: {error}")
        return False

    print(f"Dung luong: {format_bytes(file_size)}")
    print(f"SHA-256 Server cong bo: {expected_hash}")
    print(f"Noi luu: {destination}")
    try:
        temporary_path = make_temporary_download_path(destination.parent)
    except OSError as error:
        protocol.send_json(sock, protocol.error_message("Cannot create temporary download file"))
        print(f"[ERROR] Khong the tao file tam de Download: {error}")
        return False

    try:
        protocol.send_json(sock, {"status": protocol.STATUS_READY})
        actual_hash = protocol.recv_verified_file(
            sock, temporary_path, file_size, expected_hash,
            chunk_size=chunk_size,
            progress=make_progress_callback("Dang Download"),
        )
    except protocol.ChecksumMismatch as error:
        # Da nhan du size byte; co the gui ERROR ma khong lam lech luong TCP.
        protocol.send_json(sock, protocol.error_message("Checksum mismatch"))
        print(f"[ERROR] Kiem tra SHA-256 that bai: {error}")
        if temporary_path.exists():
            temporary_path.unlink()
        return False
    except Exception:
        # Timeout, mat ket noi hoac loi ghi: khong de lai file tam. Caller se
        # dong socket vi khong the chac chan ranh gioi giao thuc con dong bo.
        if temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass
        raise

    # Chi cong bo sau khi nhan du byte va SHA-256 hop le. os.link la thao tac
    # nguyen tu va khong ghi de file dich neu no xuat hien trong luc dang tai.
    try:
        publish_download_without_overwrite(temporary_path, destination)
    except FileExistsError:
        protocol.send_json(sock, protocol.error_message("Destination already exists"))
        print(f"[ERROR] File dich da ton tai, khong ghi de: {destination}")
        return False
    except OSError as error:
        protocol.send_json(sock, protocol.error_message("Cannot publish downloaded file"))
        print(f"[ERROR] Khong the cong bo file Download: {error}")
        return False
    finally:
        if temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass

    protocol.send_json(sock, {
        "status": protocol.STATUS_SUCCESS,
        "message": "Download completed",
    })
    print("[SUCCESS] Download hoan tat.")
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


def socket_is_usable(sock):
    """Kiem tra nhanh socket co FIN/du lieu ton dong truoc giao dich moi khong.

    Socket TCP co the bi Server dong trong luc Client dang o menu. select() +
    MSG_PEEK giup phat hien FIN da den ma khong tieu thu byte nao cua giao thuc.
    Ham nay khong the du doan moi loi mang; neu loi xuat hien sau khi gui request,
    giao dich se dung va khong tu dong gui lai.
    """
    try:
        readable, _, exceptional = select.select([sock], [], [sock], 0)
        if exceptional:
            return False
        if not readable:
            return True
        pending = sock.recv(1, socket.MSG_PEEK)
        if pending == b"":
            return False
        # Sau mot giao dich hoan tat khong duoc con byte chua doc.
        raise protocol.ProtocolError(
            "Socket con du lieu chua doc truoc giao dich moi; dong ket noi de tranh lech giao thuc."
        )
    except (ConnectionError, OSError, ValueError):
        return False


def run_client(args):
    """Tai su dung mot TCP socket cho nhieu giao dich tuan tu thanh cong.

    Neu Server dong socket khi Client dang cho tai menu, Client bo socket cu va
    tao ket noi moi cho giao dich tiep theo. Giao dich dang loi khong duoc tu dong
    phat lai vi khong the biet Server da xu ly den buoc nao.
    """
    sock = None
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
                print("Client tai su dung ket noi TCP cho cac giao dich tuan tu.")
                continue

            if choice not in ("1", "2"):
                print("[ERROR] Lua chon khong hop le.")
                continue

            # Kiem tra dau vao local truoc khi mo ket noi hoac gui request.
            if choice == "1":
                source = input("Nhap duong dan file can Upload: ").strip().strip('"')
                source_path = Path(source).expanduser()
                if not source_path.exists():
                    print("[ERROR] Khong tim thay file can upload.")
                    continue
                if not source_path.is_file():
                    print("[ERROR] Duong dan upload khong phai la mot file.")
                    continue
            else:
                filename = input("Nhap ten file can Download: ").strip()
                if not protocol.is_valid_filename(filename):
                    print("[ERROR] Ten file khong hop le theo PROTOCOL.md.")
                    continue

            try:
                if sock is not None and not socket_is_usable(sock):
                    print("[CANH BAO] Ket noi cu da bi Server dong/khong con kha dung.")
                    close_socket(sock)
                    sock = None

                if sock is None:
                    sock = connect_to_server(args.host, args.port, args.timeout)

                if choice == "1":
                    upload_file(sock, source, args.chunk_size)
                else:
                    download_file(sock, filename, args.download_dir, args.chunk_size)

            except (protocol.ProtocolError, protocol.ConnectionClosed,
                    ConnectionError, TimeoutError, OSError) as error:
                print(f"\n[ERROR CONNECTION/PROTOCOL] {error}")
                print("Giao dich da dung; Client se bo ket noi nay va khong tu dong gui lai.")
                close_socket(sock)
                sock = None
                print("Hay chon lai thao tac de thuc hien tren ket noi moi.")
    except (EOFError, KeyboardInterrupt):
        print("\nClient da dung.")
    finally:
        close_socket(sock)


def parse_args():
    parser = argparse.ArgumentParser(description="TCP File Transfer Client - ET4230 De tai 13")
    parser.add_argument("--host", default=DEFAULT_HOST,
                        help=f"Dia chi IP/hostname cua Server (mac dinh lay tu server.py: {DEFAULT_HOST})")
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
