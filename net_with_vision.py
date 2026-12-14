import socket
import struct
import threading
import time
from typing import Any, Dict, Optional, Tuple
import cv2
import numpy as np

_state_lock = threading.Lock()
_tcp_servers: Dict[Tuple[str, int, bool], Dict[str, Any]] = {}
_udp_servers: Dict[Tuple[str, int, bool], Dict[str, Any]] = {}
_tcp_clients: Dict[Tuple[str, int], socket.socket] = {}
_udp_clients: Dict[Tuple[str, int], socket.socket] = {}


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed")
        buf.extend(chunk)
    return bytes(buf)


def _tcp_accept_loop(srv_state: Dict[str, Any]) -> None:
    srv = srv_state["srv"]
    stop_ev = srv_state["stop"]
    lock = srv_state["lock"]

    while not stop_ev.is_set():
        try:
            conn, _ = srv.accept()
        except (socket.timeout, TimeoutError):
            continue
        except OSError:
            break

        with lock:
            old = srv_state.get("conn")
            if old is not None:
                try:
                    old.close()
                except OSError:
                    pass
            srv_state["conn"] = conn


def _tcp_send_loop(srv_state: Dict[str, Any]) -> None:
    stop_ev = srv_state["stop"]
    lock = srv_state["lock"]

    while not stop_ev.is_set():
        with lock:
            payload = srv_state.get("payload")
            srv_state["payload"] = None
            conn = srv_state.get("conn")

        if payload is None or conn is None:
            time.sleep(0.005)
            continue

        packet = struct.pack("!I", len(payload)) + payload
        try:
            conn.sendall(packet)
        except OSError:
            with lock:
                if srv_state.get("conn") is conn:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    srv_state["conn"] = None


def _get_tcp_server(server_ip: str, server_port: int, reuse_port: bool) -> Dict[str, Any]:
    key = (server_ip, server_port, bool(reuse_port))
    with _state_lock:
        existing = _tcp_servers.get(key)
        if existing is not None:
            return existing

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if reuse_port:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((server_ip, server_port))
        srv.listen(4)
        srv.settimeout(0.2)

        srv_state: Dict[str, Any] = {
            "srv": srv,
            "lock": threading.Lock(),
            "conn": None,
            "payload": None,
            "stop": threading.Event(),
        }
        threading.Thread(target=_tcp_accept_loop, args=(srv_state,), daemon=True).start()
        threading.Thread(target=_tcp_send_loop, args=(srv_state,), daemon=True).start()
        _tcp_servers[key] = srv_state
        return srv_state


def _udp_recv_loop(srv_state: Dict[str, Any]) -> None:
    sock = srv_state["sock"]
    stop_ev = srv_state["stop"]
    lock = srv_state["lock"]
    clients = srv_state["clients"]

    while not stop_ev.is_set():
        try:
            _, addr = sock.recvfrom(1024)
        except (socket.timeout, TimeoutError):
            continue
        except OSError:
            break

        with lock:
            clients[addr] = time.monotonic()


def _get_udp_server(server_ip: str, server_port: int, reuse_address: bool) -> Dict[str, Any]:
    key = (server_ip, server_port, bool(reuse_address))
    with _state_lock:
        existing = _udp_servers.get(key)
        if existing is not None:
            return existing

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if reuse_address:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((server_ip, server_port))
        sock.settimeout(0.2)

        srv_state: Dict[str, Any] = {
            "sock": sock,
            "lock": threading.Lock(),
            "clients": {},
            "stop": threading.Event(),
        }
        threading.Thread(target=_udp_recv_loop, args=(srv_state,), daemon=True).start()
        _udp_servers[key] = srv_state
        return srv_state


def UDP_with_vision(
    frm,
    server_ip: str,
    server_port: int,
    reuse_address: bool,
    client_ip: str = "",
    client_port: int = 0,
):
    if frm is None:
        return None

    srv_state = _get_udp_server(server_ip, server_port, reuse_address)
    ok, encoded = cv2.imencode(".jpg", frm, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
    if not ok:
        return frm

    payload = encoded.tobytes()
    if len(payload) > 65507:
        h, w = frm.shape[:2]
        resized = cv2.resize(frm, (w // 2, h // 2))
        ok, encoded = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 50])
        if not ok:
            return frm
        payload = encoded.tobytes()
        if len(payload) > 65507:
            return frm

    ttl = 10.0
    now = time.monotonic()
    with srv_state["lock"]:
        clients = srv_state["clients"]
        expired = [addr for addr, seen in clients.items() if now - seen > ttl]
        for addr in expired:
            del clients[addr]
        targets = list(clients.keys())

    if client_ip and client_port:
        explicit = (client_ip, client_port)
        if explicit not in targets:
            targets.append(explicit)

    for addr in targets:
        try:
            srv_state["sock"].sendto(payload, addr)
        except OSError:
            pass

    return frm


def TCP_with_vision(frm, server_ip: str, server_port: int, reuse_port: bool):
    if frm is None:
        return None

    srv_state = _get_tcp_server(server_ip, server_port, reuse_port)
    ok, encoded = cv2.imencode(".jpg", frm)
    if not ok:
        return frm

    with srv_state["lock"]:
        srv_state["payload"] = encoded.tobytes()

    return frm


def _get_tcp_client_sock(server_ip: str, server_port: int) -> socket.socket:
    key = (server_ip, server_port)
    with _state_lock:
        sock = _tcp_clients.get(key)
        if sock is None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1.0)
            sock.connect(key)
            _tcp_clients[key] = sock
        return sock


def _reset_tcp_client_sock(server_ip: str, server_port: int) -> None:
    key = (server_ip, server_port)
    with _state_lock:
        sock = _tcp_clients.pop(key, None)
    if sock is not None:
        try:
            sock.close()
        except OSError:
            pass


def _get_udp_client_sock(server_ip: str, server_port: int) -> socket.socket:
    key = (server_ip, server_port)
    with _state_lock:
        sock = _udp_clients.get(key)
        if sock is None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(1.0)
            try:
                sock.sendto(b"HELLO", key)
            except OSError:
                pass
            _udp_clients[key] = sock
        return sock


def _decode_and_process(raw_bytes: bytes, model=None) -> Optional[np.ndarray]:
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if frame is None:
        return None

    if model is not None:
        results = model(frame, verbose=False)
        frame = results[0].plot()

    return frame


def UDP_with_vision_Client(
    server_ip: str,
    server_port: int,
    model=None,
    window_name: str = "",
    once: bool = False,
) -> Optional[np.ndarray]:
    show = bool(window_name)
    last_frame: Optional[np.ndarray] = None

    if once:
        sock = _get_udp_client_sock(server_ip, server_port)
        try:
            pkt, _ = sock.recvfrom(65535)
        except (socket.timeout, TimeoutError):
            try:
                sock.sendto(b"HELLO", (server_ip, server_port))
            except OSError:
                pass
            if show and (cv2.waitKey(1) & 0xFF == ord("q")):
                cv2.destroyWindow(window_name)
            return None

        frame = _decode_and_process(pkt, model=model)
        if frame is not None and show:
            cv2.imshow(window_name, frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                cv2.destroyWindow(window_name)
        return frame

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(1.0)
    try:
        sock.sendto(b"HELLO", (server_ip, server_port))
        while True:
            try:
                pkt, _ = sock.recvfrom(65535)
            except (socket.timeout, TimeoutError):
                try:
                    sock.sendto(b"HELLO", (server_ip, server_port))
                except OSError:
                    pass
                if show and (cv2.waitKey(1) & 0xFF == ord("q")):
                    break
                continue

            frame = _decode_and_process(pkt, model=model)
            if frame is None:
                continue

            last_frame = frame
            if show:
                cv2.imshow(window_name, frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        if show:
            cv2.destroyAllWindows()
        sock.close()

    return last_frame


def TCP_with_vision_Client(
    server_ip: str,
    server_port: int,
    model=None,
    window_name: str = "",
    once: bool = False,
) -> Optional[np.ndarray]:
    show = bool(window_name)
    last_frame: Optional[np.ndarray] = None

    if once:
        try:
            sock = _get_tcp_client_sock(server_ip, server_port)
            hdr = _recv_exact(sock, 4)
            (frame_len,) = struct.unpack("!I", hdr)
            payload = _recv_exact(sock, frame_len)
        except (socket.timeout, TimeoutError):
            if show and (cv2.waitKey(1) & 0xFF == ord("q")):
                cv2.destroyWindow(window_name)
            return None
        except OSError:
            _reset_tcp_client_sock(server_ip, server_port)
            return None

        frame = _decode_and_process(payload, model=model)
        if frame is not None and show:
            cv2.imshow(window_name, frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                cv2.destroyWindow(window_name)
        return frame

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    try:
        sock.connect((server_ip, server_port))
        while True:
            try:
                hdr = _recv_exact(sock, 4)
                (frame_len,) = struct.unpack("!I", hdr)
                payload = _recv_exact(sock, frame_len)
            except (socket.timeout, TimeoutError):
                if show and (cv2.waitKey(1) & 0xFF == ord("q")):
                    break
                continue

            frame = _decode_and_process(payload, model=model)
            if frame is None:
                continue

            last_frame = frame
            if show:
                cv2.imshow(window_name, frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        if show:
            cv2.destroyAllWindows()
        sock.close()

    return last_frame