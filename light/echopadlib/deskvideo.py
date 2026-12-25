"""Il secondo schermo come video vero, 60 fotogrammi al secondo (13/12/2026).

Le immagini JPEG si fermavano a ~25 al secondo: l'Echo le decodifica e disegna una per una col processore. Qui ffmpeg
fa un video H.264 (con la scheda NVIDIA, altrimenti col processore) e la pagina lo mette in un <video> (Media Source
Extensions), che l'Echo decodifica in hardware. ffmpeg scrive in FLV, dove ogni fotogramma ha la sua lunghezza e
arriva appena pronto; qui diventa MP4 a pezzi da un fotogramma l'uno. Un ffmpeg per ogni dispositivo che guarda."""
import functools
import os
import select
import socket
import struct
import subprocess
import time

FPS = 60


def _args(src):
    """Argomenti di cattura: quelli di grab() con i fotogrammi al secondo del video e i doppioni tolti."""
    a = list(src)
    vf = "format=yuv420p,mpdecimate=hi=1:lo=1:frac=0:keep=30"      # schermo fermo = niente dati (mezzo secondo dopo)
    if "-vf" in a:
        i = a.index("-vf")
        vf = a[i + 1] + "," + vf
        del a[i:i + 2]
    if "-framerate" in a:                              # 59,5: lo schermo dell'Echo va a 59,64 e con 60 si accumulerebbe
        a[a.index("-framerate") + 1] = "119/2"         # ritardo un po' alla volta
    return a + ["-vf", vf, "-fps_mode", "passthrough"]


NVENC = ["-c:v", "h264_nvenc", "-preset", "p2", "-tune", "ull", "-zerolatency", "1", "-delay", "0", "-rc", "vbr",
         "-cq", "23", "-b:v", "0"]
X264 = ["-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-crf", "22"]


@functools.lru_cache(maxsize=1)
def encoder():
    """Gli argomenti dell'encoder che funziona su questo PC; None se non c'e' (resta il MJPEG)."""
    for enc in (NVENC, X264):
        try:
            if subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=320x240:r=60:d=0.1",
                               "-pix_fmt", "yuv420p"] + enc + ["-f", "null", "-"], capture_output=True, timeout=15).returncode == 0:
                return enc
        except (OSError, subprocess.SubprocessError):
            return None
    return None


# --- MP4 a pezzi ---
def _box(kind, *parts):
    body = b"".join(parts)
    return struct.pack(">I", len(body) + 8) + kind + body


def _full(kind, flags, *parts):
    return _box(kind, struct.pack(">I", flags), *parts)


_MATRIX = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def header(avcc, w, h):
    """ftyp + moov. La durata e' 0: cosi' Chrome la tratta come una diretta e non mette da parte fotogrammi."""
    entry = _box(b"avc1", bytes(6), struct.pack(">H", 1), bytes(16), struct.pack(">HH", w, h),
                 struct.pack(">II", 0x480000, 0x480000), bytes(4), struct.pack(">H", 1), bytes(32),
                 struct.pack(">Hh", 24, -1), _box(b"avcC", avcc))
    stbl = _box(b"stbl", _full(b"stsd", 0, struct.pack(">I", 1), entry), _full(b"stts", 0, bytes(4)),
                _full(b"stsc", 0, bytes(4)), _full(b"stsz", 0, bytes(8)), _full(b"stco", 0, bytes(4)))
    minf = _box(b"minf", _full(b"vmhd", 1, bytes(8)),
                _box(b"dinf", _full(b"dref", 0, struct.pack(">I", 1), _full(b"url ", 1))), stbl)
    mdia = _box(b"mdia", _full(b"mdhd", 0, struct.pack(">IIIIHH", 0, 0, FPS, 0, 0x55C4, 0)),
                _full(b"hdlr", 0, bytes(4), b"vide", bytes(12), b"v\0"), minf)
    trak = _box(b"trak", _full(b"tkhd", 3, struct.pack(">IIIII", 0, 0, 1, 0, 0), bytes(8), bytes(8), _MATRIX,
                               struct.pack(">II", w << 16, h << 16)), mdia)
    mvhd = _full(b"mvhd", 0, struct.pack(">IIIIIH", 0, 0, 1000, 0, 0x10000, 0x100), bytes(10), _MATRIX, bytes(24),
                 struct.pack(">I", 2))
    mvex = _box(b"mvex", _full(b"trex", 0, struct.pack(">IIIII", 1, 1, 1, 0, 0)))
    return _box(b"ftyp", b"isom", struct.pack(">I", 512), b"isomiso5avc1mp41") + _box(b"moov", mvhd, trak, mvex)


def fragment(n, data, key):
    """Un fotogramma: n e' insieme numero e tempo (1/60 di secondo l'uno, uno dietro l'altro)."""
    def moof(off):
        return _box(b"moof", _full(b"mfhd", 0, struct.pack(">I", n + 1)), _box(
            b"traf", _full(b"tfhd", 0x020000, struct.pack(">I", 1)), _full(b"tfdt", 0x01000000, struct.pack(">Q", n)),
            _full(b"trun", 0x000701, struct.pack(">IiIII", 1, off, 1, len(data), 0x02000000 if key else 0x01010000))))
    return moof(len(moof(0)) + 8) + _box(b"mdat", data)


def _read(f, n):
    out = b""
    while len(out) < n:
        b = f.read(n - len(out))
        if not b:
            raise EOFError
        out += b
    return out


class _Bits:
    def __init__(self, data):
        self.s, self.i = "".join(f"{b:08b}" for b in data.replace(b"\0\0\3", b"\0\0")), 0

    def u(self, n):
        self.i += n
        return int(self.s[self.i - n:self.i], 2)

    def ue(self):
        z = self.s.index("1", self.i) - self.i
        self.i += z
        return self.u(z + 1) - 1


def _now(sps):
    """Scrive nell'SPS "nessun fotogramma da riordinare" (bitstream_restriction), che NVENC non mette: senza, il
    decoder dell'Echo ne tiene da parte sei, cioe' 100 ms. Se l'SPS e' di un tipo che non si conosce resta com'e'."""
    try:
        b = _Bits(sps[1:])
        if b.u(8) not in (66, 77):
            return sps
        b.u(16), b.ue(), b.ue()
        if b.ue() != 2 and (b.s[:8] == f"{66:08b}"):
            b.ue()                                     # poc type 0 (il tipo 1 nessuno lo usa)
        elif b.s[:8] == f"{77:08b}":
            return sps                                 # x264 la mette gia' da solo
        refs = b.ue()
        b.u(1), b.ue(), b.ue()
        if not b.u(1):
            return sps
        b.u(1)
        if b.u(1):
            [b.ue() for _ in range(4)]
        at = b.i
        if b.u(1):
            if b.u(1) and b.u(8) == 255:
                b.u(32)
            if b.u(1):
                b.u(1)
            if b.u(1):
                b.u(4)
                if b.u(1):
                    b.u(24)
            if b.u(1):
                b.ue(), b.ue()
            if b.u(1):
                b.u(65)
            hrd = 0
            for _ in range(2):
                if b.u(1):
                    hrd = 1
                    for _ in range((b.ue(), b.u(8))[0] + 1):
                        b.ue(), b.ue(), b.u(1)
                    b.u(20)
            if hrd:
                b.u(1)
            b.u(1)
            if b.u(1):
                return sps
            head = b.s[:b.i - 1]
        else:
            head = b.s[:at] + "1" + "0" * 8            # VUI vuota
        bits = head + "1" + "1" + "1" + "1" + "0001100" * 2 + "1" + f"{refs + 1:b}".zfill(2 * (refs + 1).bit_length() - 1) + "1"
        bits += "0" * (-len(bits) % 8)
        raw, out, zeros = int(bits, 2).to_bytes(len(bits) // 8, "big"), bytearray(sps[:1]), 0
        for c in raw:
            if zeros >= 2 and c <= 3:
                out.append(3)
                zeros = 0
            out.append(c)
            zeros = zeros + 1 if c == 0 else 0
        return bytes(out)
    except (ValueError, IndexError):
        return sps


def _avcc(a):
    n = a[6] << 8 | a[7]
    s = _now(a[8:8 + n])
    return a[:6] + struct.pack(">H", len(s)) + s + a[8 + n:] if a[5] & 31 == 1 else a


def _annexb(avcc):
    """SPS e PPS dell'avcC col prefisso 00 00 00 01, come li vuole il decoder di Android."""
    out, i, left = b"", 6, avcc[5] & 31
    for part in range(2):
        for _ in range(left):
            n = avcc[i] << 8 | avcc[i + 1]
            out += b"\0\0\0\1" + avcc[i + 2:i + 2 + n]
            i += 2 + n
        if part == 0:
            left, i = avcc[i], i + 1
    return out


def _starts(data):
    """Un fotogramma: le lunghezze (4 byte) diventano 00 00 00 01."""
    b, i = bytearray(data), 0
    while i + 4 <= len(b):
        n = int.from_bytes(b[i:i + 4], "big")
        b[i:i + 4] = b"\0\0\0\1"
        i += 4 + n
    return bytes(b)


def stream(grab, start, write, sock=None, raw=False):
    """Manda il video finche' la connessione e' aperta o lo schermo cambia misura (poi la pagina si ricollega).
    raw = per l'app Android: pacchetti [lunghezza][dati] invece di MP4 (DeskVideo.java).
    start(codec) si chiama prima del primo dato. Ritorna False se il video qui non si puo' fare."""
    enc, src = encoder(), grab()
    if not enc or not src:
        return False
    if sock is not None:                               # poca coda: se il Wi-Fi rallenta meglio saltare che accumulare
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 131072)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    inp = ["-f", "lavfi", "-re", "-i", os.environ["ECHOPAD_VIDEO_TEST"]] if os.environ.get("ECHOPAD_VIDEO_TEST") \
        else ["-thread_queue_size", "2", "-f", "x11grab"] + _args(src[1])
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-fflags", "nobuffer"] + inp +
                         ["-pix_fmt", "yuv420p"] + enc +
                         ["-profile:v", "baseline" if enc is NVENC else "main", "-bf", "0", "-g", "600",
                          "-maxrate", "16M", "-bufsize", "1600k", "-f", "flv", "-flvflags", "no_duration_filesize",
                          "-flush_packets", "1", "-"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    n, checked = 0, time.monotonic()
    started = False
    try:
        _read(p.stdout, 13)
        w = h = 0
        while True:
            now = time.monotonic()
            if now - checked > 1 or not select.select([p.stdout], [], [], 1)[0]:
                checked = now
                cur = grab()
                if not cur or cur[0] != src[0] or p.poll() is not None:
                    return True
                if sock is not None and select.select([sock], [], [], 0)[0] and not sock.recv(1, socket.MSG_PEEK):
                    return True                        # schermo fermo e nessuno che guarda piu'
                if raw and started:
                    write(bytes(4))                    # "ci sono ancora"
                continue
            kind, a, b = struct.unpack(">BBH", _read(p.stdout, 4))
            size = a << 16 | b
            body = _read(p.stdout, size + 7 + 4)[7:-4]
            if kind == 18:                             # onMetaData: misure del video
                for name in (b"width", b"height"):
                    i = body.find(name)
                    v = int(struct.unpack(">d", body[i + len(name) + 1:i + len(name) + 9])[0]) if i > 0 else 0
                    w, h = (v, h) if name == b"width" else (w, v)
            if kind != 9:
                continue
            if body[1] == 0:                           # avcC: profilo e parametri
                avcc = _avcc(body[5:])
                start("avc1." + avcc[1:4].hex())
                started = True
                if raw:
                    sets = struct.pack(">HH", w, h) + _annexb(avcc)
                    write(struct.pack(">I", len(sets)) + sets)
                else:
                    write(header(avcc, w, h))
            elif body[1] == 1:
                write(struct.pack(">I", len(body) - 5) + _starts(body[5:]) if raw else
                      fragment(n, body[5:], body[0] >> 4 == 1))
                n += 1
    except EOFError:
        return started
    finally:
        p.kill()
        p.wait()
