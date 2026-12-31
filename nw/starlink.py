"""Optional Starlink dish stats via local plaintext gRPC (read-only get_status)."""
import socket
import struct

from nw.status import not_connected, ok

# Request.get_status = 1004, Response.dish_get_status = 2004
GET_STATUS_FIELD = 1004
DISH_STATUS_FIELD = 2004


def _varint(n):
    out = bytearray()
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n & 0x7F)
    return bytes(out)


def _read_varint(buf, i):
    shift = 0
    n = 0
    while True:
        if i >= len(buf):
            raise ValueError("truncated varint")
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        if not (b & 0x80):
            return n, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def encode_get_status_request():
    # length-delimited empty GetStatusRequest
    return _varint((GET_STATUS_FIELD << 3) | 2) + _varint(0)


def decode_fields(buf):
    i = 0
    fields = {}
    while i < len(buf):
        key, i = _read_varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            val, i = _read_varint(buf, i)
        elif wire == 1:
            val = buf[i:i + 8]
            i += 8
        elif wire == 2:
            length, i = _read_varint(buf, i)
            val = buf[i:i + length]
            i += length
        elif wire == 5:
            val = buf[i:i + 4]
            i += 4
        else:
            break
        fields.setdefault(field, []).append((wire, val))
    return fields


def _first(fields, num):
    items = fields.get(num)
    return items[0][1] if items else None


def _float(fields, num):
    raw = _first(fields, num)
    if raw is None or not isinstance(raw, (bytes, bytearray)) or len(raw) != 4:
        return None
    return struct.unpack("<f", raw)[0]


def _string(fields, num):
    raw = _first(fields, num)
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray)):
        return raw.decode("utf-8", "replace")
    return str(raw)


def decode_dish_status(payload):
    if payload and len(payload) >= 5 and payload[0] in (0, 1):
        # gRPC length prefix
        length = struct.unpack("!I", payload[1:5])[0]
        payload = payload[5:5 + length]
    top = decode_fields(payload)
    dish_raw = _first(top, DISH_STATUS_FIELD)
    if dish_raw is None:
        # maybe already the dish message
        dish = top
    else:
        dish = decode_fields(dish_raw)
    info_raw = _first(dish, 1)
    info = decode_fields(info_raw) if isinstance(info_raw, (bytes, bytearray)) else {}
    state_raw = _first(dish, 2)
    state = decode_fields(state_raw) if isinstance(state_raw, (bytes, bytearray)) else {}
    obs_raw = _first(dish, 1004)
    obs = decode_fields(obs_raw) if isinstance(obs_raw, (bytes, bytearray)) else {}
    down = _float(dish, 1007)
    up = _float(dish, 1008)
    return {
        "id": _string(info, 1),
        "hardware_version": _string(info, 2),
        "software_version": _string(info, 3),
        "country_code": _string(info, 4),
        "uptime_s": _first(state, 1),
        "pop_ping_drop_rate": _float(dish, 1003),
        "fraction_obstructed": _float(obs, 1),
        "downlink_bps": down,
        "uplink_bps": up,
        "downlink_mbps": round(down / 1e6, 2) if down is not None else None,
        "uplink_mbps": round(up / 1e6, 2) if up is not None else None,
        "pop_ping_latency_ms": _float(dish, 1009),
        "currently_obstructed": None,
    }


def dish_reachable(host, port, timeout=1.5):
    try:
        sock = socket.create_connection((host, int(port)), timeout=timeout)
        sock.close()
        return True
    except OSError:
        return False


def _hpack_literal(name, value):
    nb = name.encode()
    vb = value.encode()
    if len(nb) > 126 or len(vb) > 126:
        raise ValueError("header too long")
    return bytes([0x00, len(nb)]) + nb + bytes([len(vb)]) + vb


def _frame(ftype, flags, stream, payload):
    length = len(payload)
    header = struct.pack("!I", length)[1:] + bytes([ftype, flags]) + struct.pack("!I", stream & 0x7FFFFFFF)
    return header + payload


def _read_frame(sock):
    hdr = b""
    while len(hdr) < 9:
        chunk = sock.recv(9 - len(hdr))
        if not chunk:
            raise OSError("connection closed")
        hdr += chunk
    length = int.from_bytes(hdr[0:3], "big")
    ftype, flags = hdr[3], hdr[4]
    stream = int.from_bytes(hdr[5:9], "big") & 0x7FFFFFFF
    payload = b""
    while len(payload) < length:
        chunk = sock.recv(length - len(payload))
        if not chunk:
            raise OSError("connection closed")
        payload += chunk
    return ftype, flags, stream, payload


def fetch_status_bytes(host="192.168.100.1", port=9200, timeout=4):
    """Minimal HTTP/2 gRPC unary call: Device/Handle get_status."""
    sock = socket.create_connection((host, int(port)), timeout=timeout)
    sock.settimeout(timeout)
    try:
        sock.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n")
        sock.sendall(_frame(4, 0, 0, b""))  # SETTINGS
        # ACK any server settings / read preface frames briefly
        sock.settimeout(0.4)
        try:
            for _ in range(6):
                ftype, flags, stream, payload = _read_frame(sock)
                if ftype == 4 and not (flags & 0x1):
                    sock.sendall(_frame(4, 0x1, 0, b""))  # SETTINGS ACK
        except (socket.timeout, OSError):
            pass
        sock.settimeout(timeout)

        headers = b"".join([
            _hpack_literal(":method", "POST"),
            _hpack_literal(":scheme", "http"),
            _hpack_literal(":path", "/SpaceX.API.Device.Device/Handle"),
            _hpack_literal(":authority", "%s:%s" % (host, port)),
            _hpack_literal("content-type", "application/grpc"),
            _hpack_literal("te", "trailers"),
            _hpack_literal("user-agent", "nodewatch"),
        ])
        sock.sendall(_frame(1, 0x4, 1, headers))  # HEADERS END_HEADERS
        message = encode_get_status_request()
        grpc_payload = bytes([0]) + struct.pack("!I", len(message)) + message
        sock.sendall(_frame(0, 0x1, 1, grpc_payload))  # DATA END_STREAM

        data = b""
        deadline_frames = 40
        while deadline_frames:
            deadline_frames -= 1
            ftype, flags, stream, payload = _read_frame(sock)
            if ftype == 4 and not (flags & 0x1):
                sock.sendall(_frame(4, 0x1, 0, b""))
            elif ftype == 6 and not (flags & 0x1):  # PING
                sock.sendall(_frame(6, 0x1, 0, payload))
            elif ftype == 0 and stream == 1:
                data += payload
                if flags & 0x1:
                    break
            elif ftype == 1 and stream == 1 and (flags & 0x1):
                break
            elif ftype == 3:
                raise OSError("gRPC reset")
            elif ftype == 7:
                raise OSError("GOAWAY")
        if not data:
            raise OSError("empty dish response")
        return data
    finally:
        sock.close()


def collect_starlink(cfg):
    cfg = cfg or {}
    host = cfg.get("host") or "192.168.100.1"
    port = int(cfg.get("port") or 9200)
    if not dish_reachable(host, port):
        return not_connected("starlink", "dish not reachable at %s:%s" % (host, port))
    try:
        raw = fetch_status_bytes(host, port)
        metrics = decode_dish_status(raw)
    except Exception as exc:
        return not_connected("starlink", "dish gRPC failed: %s" % exc)
    metrics["host"] = host
    latency = metrics.get("pop_ping_latency_ms")
    detail = "dish up"
    if latency is not None:
        detail = "PoP ping %.0f ms" % latency
    return ok("starlink", detail, metrics)
