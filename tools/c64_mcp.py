#!/usr/bin/env python3
"""c64_mcp.py - an MCP server (stdio, Python standard library only) for the C64 in VICE.

An AI agent (Claude Code: the kit's .mcp.json) drives the emulated C64 and debugs a program in
it: screen text (read from the C64's memory where the VIC-II takes it) and screenshots, keys
(keyboard buffer and keyboard matrix, RESTORE), joysticks, registers, memory (with banks),
disassembly, breakpoints (execution, memory reads and writes, conditions), stepping, the CPU
history, labels from ca65/cc65. It talks to tools/c64_ctl.py (make mcp), which holds VICE's
binary and text monitors; make mcp has to be running first.

Addresses: $0801, 0x0801, 0801h, #2049 (decimal), or a label (main = cc65's _main, after
load_labels or start_program).
"""
import base64
import json
import os
import re
import shutil
import socket
import struct
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I leaves our folder out
import c64_chips

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(KIT, "build", "mcp")
SOCK = os.path.join(DIR, "ctl.sock")
PROTO = "2025-06-18"
FPS = 50.0                                  # PAL; VICE runs at real speed

# keyboard matrix (row = CIA1 port A bit, column = port B bit), as in tools/c64shot.py
MATRIX = {}
for _row, _keys in enumerate([
        ["DEL", "RETURN", "RIGHT", "F7", "F1", "F3", "F5", "DOWN"],
        ["3", "W", "A", "4", "Z", "S", "E", "LSHIFT"],
        ["5", "R", "D", "6", "C", "F", "T", "X"],
        ["7", "Y", "G", "8", "B", "H", "U", "V"],
        ["9", "I", "J", "0", "M", "K", "O", "N"],
        ["+", "P", "L", "-", ".", ":", "@", ","],
        ["POUND", "*", ";", "HOME", "RSHIFT", "=", "UPARROW", "/"],
        ["1", "LEFTARROW", "CTRL", "2", "SPACE", "CBM", "Q", "RUNSTOP"]]):
    for _col, _k in enumerate(_keys):
        MATRIX[_k] = (_row, _col)
# names and characters -> matrix keys (shifted ones with LSHIFT)
ALIAS = {"RETURN": ["RETURN"], "ENTER": ["RETURN"], "SPACE": ["SPACE"], "DEL": ["DEL"],
         "DELETE": ["DEL"], "BACKSPACE": ["DEL"], "INST": ["LSHIFT", "DEL"], "INSERT": ["LSHIFT", "DEL"],
         "HOME": ["HOME"], "CLR": ["LSHIFT", "HOME"], "CLEAR": ["LSHIFT", "HOME"], "DOWN": ["DOWN"],
         "UP": ["LSHIFT", "DOWN"], "RIGHT": ["RIGHT"], "LEFT": ["LSHIFT", "RIGHT"],
         "F1": ["F1"], "F3": ["F3"], "F5": ["F5"], "F7": ["F7"], "F2": ["LSHIFT", "F1"],
         "F4": ["LSHIFT", "F3"], "F6": ["LSHIFT", "F5"], "F8": ["LSHIFT", "F7"],
         "RUNSTOP": ["RUNSTOP"], "STOP": ["RUNSTOP"], "ESC": ["RUNSTOP"], "RESTORE": ["RESTORE"],
         "CTRL": ["CTRL"], "CONTROL": ["CTRL"], "CBM": ["CBM"], "COMMODORE": ["CBM"],
         "SHIFT": ["LSHIFT"], "LSHIFT": ["LSHIFT"], "RSHIFT": ["RSHIFT"], "POUND": ["POUND"],
         "LEFTARROW": ["LEFTARROW"], "UPARROW": ["UPARROW"], "£": ["POUND"], "←": ["LEFTARROW"],
         "↑": ["UPARROW"], "^": ["UPARROW"], "_": ["LEFTARROW"]}
SHIFTED = {"!": "1", '"': "2", "#": "3", "$": "4", "%": "5", "&": "6", "'": "7", "(": "8", ")": "9",
           "<": ",", ">": ".", "?": "/", "[": ":", "]": ";"}
# PETSCII for the keyboard buffer
PETSCII_NAMES = {"RETURN": 13, "ENTER": 13, "DEL": 20, "DELETE": 20, "BACKSPACE": 20, "INST": 148,
                 "HOME": 19, "CLR": 147, "UP": 145, "DOWN": 17, "LEFT": 157, "RIGHT": 29,
                 "F1": 133, "F3": 134, "F5": 135, "F7": 136, "F2": 137, "F4": 138, "F6": 139,
                 "F8": 140, "RUNSTOP": 3, "SPACE": 32}
STICK = {"up": 1, "down": 2, "left": 4, "right": 8}
OPS = {"exec": 4, "read": 1, "load": 1, "write": 2, "store": 2, "access": 3}


class Error(Exception):
    pass


def petscii(c):
    o = ord(c)
    if c == "\n":
        return 13
    if "a" <= c <= "z":
        return o - 32               # unshifted letter
    if "A" <= c <= "Z":
        return o + 128              # shifted letter
    if 32 <= o < 96 and c not in "\\_`":
        return o
    if c == "£":
        return 92
    if c in "←_":
        return 95
    if c == "↑":
        return 94
    raise Error(f"no PETSCII character for {c!r}")


def screen_char(c, lower):
    """a screen code as a readable character"""
    c &= 0x7F                                       # reverse characters as normal ones
    if c == 0:
        return "@"
    if c <= 26:
        return chr(c + (96 if lower else 64))
    if c < 32:
        return "[£]↑←"[c - 27]
    if c < 64:
        return chr(c)
    if lower and 65 <= c <= 90:
        return chr(c)
    return " " if c == 96 else "▒"                  # graphics characters


def png(w, h, rows):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raw = b"".join(b"\0" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


class Session:
    def __init__(self):
        self.f = None
        self.labels = {}                    # name (without the leading dot) -> address
        self.by_addr = {}
        self.label_file = None
        self.bps = []                       # {"id", "cps": [VICE checkpoint numbers], "what"}
        self.next_id = 1
        self.unfinished = False             # a step over/out that a breakpoint cut short: VICE goes on waiting for its end
        self.regnames = None                # register id -> name
        self.banks = None                   # bank name -> number

    # ---- c64_ctl.py ----------------------------------------------------------------------------

    def ctl(self, **req):
        for attempt in (0, 1):
            if self.f is None:
                if not os.path.exists(SOCK):
                    raise Error(f"VICE is not running for MCP: start it with 'make mcp' in the kit ({KIT})")
                s = socket.socket(socket.AF_UNIX)
                s.connect(SOCK)
                self.f = s.makefile("rw", encoding="latin1")
                if getattr(self, "connected", False):
                    self.forget_vice()
                self.connected = True
            try:
                self.f.write(json.dumps(req) + "\n")
                self.f.flush()
                line = self.f.readline()
                if not line:
                    raise OSError("closed")
                ans = json.loads(line)
                if not ans.get("ok"):
                    raise Error(ans.get("error", "failed"))
                return ans
            except OSError:
                self.f = None
                if attempt or req.get("op") == "quit":
                    raise Error("the connection to c64_ctl.py is gone (VICE ended?)")

    def forget_vice(self):
        """a new VICE (make mcp again, maybe with another program): its labels and checkpoints
        are not those of the old one - else start_program took the old program's labels"""
        self.labels = {}
        self.by_addr = {}
        self.label_file = None
        self.tried_labels = False
        self.bps = []

    def bin(self, *cmds):
        """binary monitor commands: [(type, body bytes)] -> list of answers (body as bytes)"""
        out = self.ctl(op="bin", cmds=[[t, b.hex()] for t, b in cmds])["out"]
        for c, o in zip(cmds, out):
            if o["err"]:
                raise Error(f"VICE refused monitor command {c[0]:#x} (error {o['err']:#x})")
            o["data"] = bytes.fromhex(o["body"])
        return out

    def text(self, cmd):
        return self.ctl(op="text", cmd=cmd)["out"]

    # ---- addresses and labels ------------------------------------------------------------------

    def auto_labels(self):
        """a new session: the labels of make mcp's program (NAME.lbl next to it), once"""
        if self.label_file is None and not getattr(self, "tried_labels", False):
            self.tried_labels = True
            prg = self.ctl(op="status").get("prg")
            lbl = os.path.splitext(prg)[0] + ".lbl" if prg else None
            if lbl and os.path.exists(lbl):
                try:
                    self.t_load_labels(lbl)
                except Error:
                    pass

    def addr(self, a):
        a = str(a).strip()
        self.auto_labels()
        for pat, base in ((r"\$([0-9a-fA-F]{1,4})", 16), (r"0[xX]([0-9a-fA-F]{1,4})", 16),
                          (r"([0-9a-fA-F]{1,4})[hH]", 16), (r"#(\d+)", 10), (r"(\d+)", 10)):
            m = re.fullmatch(pat, a)
            if m:
                return int(m.group(1), base) & 0xFFFF
        n = a.lstrip(".")
        for k in (n, "_" + n):
            if k in self.labels:
                return self.labels[k]
        raise Error(f"unknown address or label {a!r} (load_labels first?)")

    def label(self, a):
        if a in self.by_addr:
            return self.by_addr[a]
        best = None                         # name+offset only above the zero page and stack
        for v, n in self.by_addr.items():
            if 0x200 <= v <= a and a - v < 0x200 and (best is None or v > best[0]):
                best = (v, n)
        return f"{best[1]}+{a - best[0]:X}" if best else ""

    def t_load_labels(self, path):
        path = os.path.abspath(path)
        if not os.path.exists(path):
            raise Error(f"no {path}")
        labels = {}
        with open(path, errors="replace") as f:
            for line in f:
                m = re.match(r"\s*al\s+(?:C:)?([0-9a-fA-F]{4,6})\s+\.?([A-Za-z_@][\w@.]*)", line) or \
                    re.match(r"\s*\.?([A-Za-z_@][\w@.]*)\s*[:=]\s*\$?([0-9a-fA-F]{2,6})\s*$", line)
                if not m:
                    continue
                a, n = m.groups() if line.lstrip().startswith("al") else m.groups()[::-1]
                if n.startswith("__") or n.startswith("@"):  # the linker's own names, cc65's
                    continue                                # local labels (@L1 in every function)
                labels[n] = int(a, 16) & 0xFFFF
        if not labels:
            raise Error(f"no labels in {path} (ca65/ld65 -Ln format: 'al 000801 .name')")
        os.makedirs(DIR, exist_ok=True)
        lab = os.path.join(DIR, "labels.lbl")
        with open(lab, "w") as f:
            for n, a in sorted(labels.items(), key=lambda x: x[1]):
                f.write(f"al C:{a:04x} .{n}\n")
        self.text("clear_labels")
        out = self.text(f'll "{lab}"').strip()
        self.labels = labels
        self.by_addr = {}
        for n, a in sorted(labels.items()):     # an address: prefer C names, then the shortest
            old = self.by_addr.get(a)
            if old is None or (n.startswith("_") and not old.startswith("_")) or \
                    (n.startswith("_") == old.startswith("_") and len(n) < len(old)):
                self.by_addr[a] = n
        self.label_file = path
        return f"{len(labels)} labels from {path}" + (f" (VICE: {out})" if out else "")

    # ---- registers and state ---------------------------------------------------------------------

    def registers(self):
        if self.regnames is None:
            d = self.bin((0x83, b"\0"))[0]["data"]
            n, o, self.regnames = struct.unpack_from("<H", d)[0], 2, {}
            for _ in range(n):
                size, rid, bits, ln = d[o], d[o + 1], d[o + 2], d[o + 3]
                self.regnames[rid] = d[o + 4:o + 4 + ln].decode()
                o += 1 + size
        d = self.bin((0x31, b"\0"))[0]["data"]
        n, o, regs = struct.unpack_from("<H", d)[0], 2, {}
        for _ in range(n):
            size, rid, val = d[o], d[o + 1], struct.unpack_from("<H", d, o + 2)[0]
            regs[self.regnames.get(rid, f"r{rid}")] = val
            o += 1 + size
        return regs

    def instruction(self, pc):
        lines = [l for l in self.text(f"d {pc:04x} {pc:04x}").splitlines()
                 if re.match(r"\.C:[0-9a-f]{4}  [0-9A-F]{2} ", l)]
        return re.sub(r"^\.C:[0-9a-f]{4}\s+", "", lines[0]).strip() if lines else ""

    def report(self, st, full=True):
        out = {"state": st["state"]}
        if st.get("jam"):
            out["jam"] = "the CPU executed a JAM (KIL) opcode"
        if st["state"] != "stopped":
            return out
        if full:
            r = self.registers()
            pc = r.get("PC", st.get("pc", 0))
            fl = r.get("FL", 0)
            out.update(pc=f"${pc:04X}", A=f"{r.get('A', 0):02X}", X=f"{r.get('X', 0):02X}",
                       Y=f"{r.get('Y', 0):02X}", SP=f"{r.get('SP', 0):02X}",
                       P="".join(c if fl & (0x80 >> i) else "-" for i, c in enumerate("NV-BDIZC")))
            if "LIN" in r:
                out["raster"] = f"line {r['LIN']} cycle {r.get('CYC', 0)}"
            if "01" in r:
                out["port_01"] = f"{r['01']:02X}"
            out["instruction"] = self.instruction(pc)
        else:
            pc = st.get("pc", 0)
            out["pc"] = f"${pc:04X}"
        if self.label(pc):
            out["at"] = self.label(pc)
        if st.get("checkpoint") is not None:
            b = [b for b in self.bps if st["checkpoint"] in b["cps"]]
            out["breakpoint"] = b[0]["what"] if b else f"VICE checkpoint {st['checkpoint']}"
            by = self.last_instruction(pc) if b and b[0].get("kind") else None
            if by is not None:              # VICE stops behind the instruction that did it
                out["watch"] = f"{b[0]['place']} is {b[0]['kind']} by the instruction at ${by:04X}"
        return out

    def last_instruction(self, pc):
        ran = [int(a, 16) for a in re.findall(r"^\.C:([0-9a-f]{4})  ", self.text("chis 4"), re.M)]
        while ran and ran[-1] == pc:        # the one it stands at
            ran.pop()
        return ran[-1] if ran else None

    def t_status(self):
        self.auto_labels()
        out = self.report(self.ctl(op="status"))
        out["breakpoints"] = [b["what"] for b in self.bps]
        out["labels"] = self.label_file
        return json.dumps(out, indent=1)

    def t_registers(self):
        st = self.ctl(op="status")
        if st["state"] != "stopped":            # a look while it runs: stopped for milliseconds
            r = self.registers()
            return json.dumps({k: f"{v:04X}" if k == "PC" else v for k, v in r.items()}) + \
                " (read while running)"
        out = self.report(st)
        out.pop("state")
        return json.dumps(out, indent=1)

    def t_set_register(self, name, value):
        n = str(name).upper()
        if n not in REGISTERS:
            raise Error(f"registers: {', '.join(REGISTERS)}")
        if self.ctl(op="status")["state"] != "stopped":
            raise Error("the C64 is running: pause first (or set a breakpoint)")
        v = self.addr(value)
        flag = FLAGS.get(n)
        if v > (1 if flag else 0xFFFF if n == "PC" else 0xFF):
            raise Error(f"{n}: 0 or 1" if flag else f"{n} has 8 bits")
        r = self.registers()
        if flag:
            n, v = "FL", r["FL"] | flag if v else r["FL"] & ~flag
        rid = [i for i, k in self.regnames.items() if k == n][0]
        self.bin((0x32, struct.pack("<BHBBH", 0, 1, 3, rid, v)))
        return self.t_registers()

    def t_chips(self):
        st = self.ctl(op="status")["state"]
        d, s, c1, c2 = (self.read(a, n, "io") for a, n in ((0xD000, 0x2F), (0xD400, 0x20), (0xDC00, 16), (0xDD00, 16)))
        p = c64_chips.screen_address(d, c2) + 0x3F8
        dumps = [self.text(f"io {a}") for a in ("d000", "dc00", "dd00")]
        return json.dumps({"state": st, "chips": c64_chips.describe(d, s, c1, c2, (p, self.read(p, 8, "ram")), dumps, self.registers())},
                          indent=1)

    # ---- memory ----------------------------------------------------------------------------------

    def bank(self, name):
        if self.banks is None:
            d = self.bin((0x82, b""))[0]["data"]
            n, o, self.banks = struct.unpack_from("<H", d)[0], 2, {}
            for _ in range(n):
                size, num, ln = d[o], struct.unpack_from("<H", d, o + 1)[0], d[o + 3]
                self.banks[d[o + 4:o + 4 + ln].decode()] = num
                o += 1 + size
        if name not in self.banks:
            raise Error(f"bank: one of {', '.join(self.banks)}")
        return self.banks[name]

    def read(self, a, n, bank="cpu"):
        b, out = self.bank(bank), b""
        cmds = []
        for i in range(0, n, 0x1000):
            s = (a + i) & 0xFFFF
            e = min(s + min(0x1000, n - i) - 1, 0xFFFF)
            cmds.append((0x01, struct.pack("<BHHBH", 0, s, e, 0, b)))
        for o in self.bin(*cmds):
            out += o["data"][2:]
        return out[:n]

    def t_read_memory(self, addr, length=64, bank="cpu"):
        a, n = self.addr(addr), max(1, min(int(length), 4096))
        bs = self.read(a, n, bank)
        lines = []
        for i in range(0, len(bs), 16):
            chunk = bs[i:i + 16]
            lines.append(f"{(a + i) & 0xFFFF:04X}  {' '.join(f'{b:02x}' for b in chunk):<47}  "
                         + "".join(chr(b) if 32 <= b < 127 else "." for b in chunk))
        return "\n".join(lines)

    def t_write_memory(self, addr, data, bank="cpu"):
        bs = bytes.fromhex(data.replace(" ", ""))
        if not bs:
            raise Error("no bytes")
        a = self.addr(addr)
        if a + len(bs) > 0x10000:
            raise Error("past $FFFF")
        self.bin((0x02, struct.pack("<BHHBH", 0, a, a + len(bs) - 1, 0, self.bank(bank)) + bs))
        return f"{len(bs)} bytes written at ${a:04X}"

    def t_disassemble(self, addr=None, count=16):
        count = max(1, min(int(count), 300))
        self.auto_labels()
        if addr is None:
            st = self.ctl(op="status")
            a = st["pc"] if st["state"] == "stopped" else self.registers()["PC"]
        else:
            a = self.addr(addr)
        out = self.text(f"d {a:04x} {min(a + 3 * count, 0xFFFF):04x}")
        lines, n = [], 0
        for l in out.splitlines():
            if not l.strip():
                continue
            lines.append(l.rstrip())
            if re.match(r"\.C:[0-9a-f]{4}  [0-9A-F]{2} ", l):
                n += 1
                if n == count:
                    break
        return "\n".join(lines) or out.strip()

    # ---- the screen ------------------------------------------------------------------------------

    def t_screen_text(self):
        io = self.read(0xD011, 8, "io")
        d011, d016, d018 = io[0], io[5], io[7]
        dd00 = self.read(0xDD00, 1, "io")[0]
        vbank = (3 - (dd00 & 3)) * 0x4000
        if not d011 & 0x10:
            return "(the screen is blanked: $D011 bit 4 is off)"
        if d011 & 0x20:
            return f"(bitmap mode: $D011={d011:02X}, $D018={d018:02X}, VIC bank ${vbank:04X} - use screenshot)"
        base = vbank + (d018 >> 4) * 0x400
        charset = vbank + ((d018 >> 1) & 7) * 0x800
        rom = (vbank in (0, 0x8000)) and ((d018 >> 1) & 6) == 2     # $1000/$1800: the char ROM
        lower = d018 & 2
        scr = self.read(base, 1000, "ram")
        ecm = d011 & 0x40
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I leaves our folder out
        import c64text
        chars = None if rom else c64text.own_set_chars(self.read(charset, 0x800, "ram"), graphics="▒")
        rows = c64text.lines(scr, lower, chars, "▒", ecm)
        head = []
        if not rom:
            head.append(f"(own character set at ${charset:04X}: glyphs matched against the ROM's, the rest ▒)"
                        if chars else f"(own character set at ${charset:04X}: characters as the ROM would show them)")
        if d016 & 0x10:
            head.append("(multicolour text mode)")
        return "\n".join(head + rows) if rows or head else "(empty screen)"

    def t_screenshot(self, path=None):
        d, p = [o["data"] for o in self.bin((0x84, b"\0\0"), (0x91, b"\0"))]
        info = struct.unpack_from("<I", d, 0)[0]
        dw, dh, xo, yo, iw, ih, bpp = struct.unpack_from("<HHHHHHB", d, 4)
        buf = d[4 + info + 4:]
        n, o, pal = struct.unpack_from("<H", p, 0)[0], 2, []
        for _ in range(n):
            pal.append(bytes(p[o + 1:o + 4]))
            o += 1 + p[o]
        x0, y0 = max(0, xo - 32), max(0, yo - 35)           # 32/35 pixels of border around 320x200
        x1, y1 = min(dw, xo + iw + 32), min(dh, yo + ih + 35)
        rows = [b"".join(pal[buf[y * dw + x]] for x in range(x0, x1)) for y in range(y0, y1)]
        data = png(x1 - x0, y1 - y0, rows)
        path = os.path.abspath(path) if path else os.path.join(DIR, "screenshot.png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return [{"type": "image", "data": base64.b64encode(data).decode(), "mimeType": "image/png"},
                {"type": "text", "text": f"saved as {path}"}]

    # ---- input -----------------------------------------------------------------------------------

    def running(self):
        """input needs a running C64: a stopped one runs on first (not after the input: a stop
        that the input causes at once, e.g. RESTORE -> NMI, must not be resumed)"""
        if self.ctl(op="status")["state"] == "stopped":
            self.ctl(op="resume", type=0xAA, wait=0)

    def run_for(self, frames):
        """about N frames (real time) or until a breakpoint stops the C64"""
        return self.ctl(op="wait_stop", timeout=int(frames / FPS * 1000))

    def stopped_note(self, st):
        return " - stopped: " + json.dumps(self.report(st)) if st["state"] == "stopped" else ""

    def t_type_text(self, text):
        """through the keyboard buffer (VICE feeds it while the KERNAL takes keys)"""
        data = bytes(petscii(c) for c in text)
        self.running()
        for i in range(0, len(data), 64):
            self.bin((0x72, bytes([len(data[i:i + 64])]) + data[i:i + 64]))
            st = self.run_for(2 * len(data[i:i + 64]) + 2)
            if st["state"] == "stopped":
                return f"typed {i} of {len(data)} characters{self.stopped_note(st)}"
        # until the KERNAL buffer is empty (a program that reads no keys: give up after 2 s)
        end = time.time() + 2
        while time.time() < end and self.read(0xC6, 1)[0]:
            st = self.run_for(2)
            if st["state"] == "stopped":
                return f"typed {len(data)} characters{self.stopped_note(st)}"
        left = self.read(0xC6, 1)[0]
        return f"typed {len(data)} characters" + (f" ({left} still in the keyboard buffer: does the "
                                                  "program read keys?)" if left else "")

    def keys_of(self, key):
        parts = [key] if len(key) == 1 else (key[:-2].split("+") + ["+"] if key.endswith("++") else key.split("+"))
        out = []
        for p in parts:
            u = p.upper()
            if u in ALIAS:
                out += ALIAS[u]
            elif p in SHIFTED:
                out += ["LSHIFT", SHIFTED[p]]
            elif len(p) == 1 and p.isalpha() and p.isupper():
                out += ["LSHIFT", p]
            elif u in MATRIX:
                out.append(u)
            else:
                raise Error(f"unknown key {p!r}")
        seen = []                                   # each key once, the modifiers first
        for k in out:
            if k not in seen:
                seen.append(k)
        mods = [k for k in seen if k in ("LSHIFT", "RSHIFT", "CTRL", "CBM", "RUNSTOP") and len(seen) > 1]
        return mods + [k for k in seen if k not in mods]

    def t_press_key(self, key, frames=3):
        """keyboard matrix: real key presses, for the KERNAL and for programs that scan keys"""
        n = max(1, min(int(frames), 500))
        keys = self.keys_of(key)
        self.running()
        cmds = []
        for i, k in enumerate(keys):                # down 2 frames apart, up together
            hold = n + 2 * (len(keys) - 1 - i)
            row, col = (0xFF, 0) if k == "RESTORE" else MATRIX[k]
            cmds.append((i, struct.pack("<BBBH", row, col, 1, hold)))
        st = None
        for i, body in cmds:
            if i:
                st = self.run_for(2)
                if st["state"] == "stopped":
                    return f"pressed {key} (not all keys yet){self.stopped_note(st)}"
            self.bin((0x74, body))
        st = self.run_for(n + 3)
        return f"pressed {key} ({'+'.join(keys)} in the matrix){self.stopped_note(st)}"

    def t_joystick(self, direction="none", fire=False, frames=10, port=2):
        bits = 0
        for d in direction.lower().replace(" ", "").split("+"):
            if d in ("", "none", "centre", "center"):
                continue
            if d == "fire":
                fire = True
                continue
            if d not in STICK:
                raise Error(f"unknown direction {d!r} (up down left right, e.g. up+left)")
            bits |= STICK[d]
        port, n = int(port), max(1, min(int(frames), 3000))
        if port not in (1, 2):
            raise Error("port: 1 or 2")
        self.running()
        self.bin((0xA3, struct.pack("<BHH", port, bits | (16 if fire else 0), n)))
        st = self.run_for(n + 2)
        return f"joystick {port}: {direction}{' + fire' if fire else ''} for {n} frames{self.stopped_note(st)}"

    def t_run_frames(self, frames=50):
        self.running()
        st = self.run_for(max(1, min(int(frames), 30000)))
        return json.dumps(self.report(st))

    # ---- breakpoints and execution -------------------------------------------------------------

    def t_breakpoint(self, action="list", addr=None, end=None, watch=None, condition=None, index=None):
        if action == "list":
            if not self.bps:
                return "no breakpoints"
            return "\n".join(f"{b['id']}: {b['what']}" for b in self.bps)
        if action == "clear":
            cps = [c for b in self.bps for c in b["cps"]]
            self.bps = []
            if cps:
                self.bin(*[(0x13, struct.pack("<I", c)) for c in cps])
            return "no breakpoints"
        if action == "remove":
            b = [b for b in self.bps if b["id"] == index]
            if not b:
                raise Error(f"no breakpoint {index}")
            self.bps.remove(b[0])
            self.bin(*[(0x13, struct.pack("<I", c)) for c in b[0]["cps"]])
            return self.t_breakpoint("list")
        if action != "add":
            raise Error("action: add, remove, clear or list")
        if addr is not None:
            op, what, target = 4, "exec", addr
        elif watch:
            kind, _, target = watch.partition(":") if ":" in watch else ("access", "", watch)
            if kind.lower() not in OPS or kind.lower() == "exec":
                raise Error("watch: read:ADDR, write:ADDR or access:ADDR (a range: write:$D020-$D021)")
            op, what = OPS[kind.lower()], kind.lower()
        else:
            raise Error("add needs addr or watch (condition only together with one of them)")
        lo, _, hi = str(target).partition("-") if re.fullmatch(r"\S+-\S+", str(target)) else (target, "", end)
        a = self.addr(lo)
        e = self.addr(hi) if hi not in (None, "") else a
        d = self.bin((0x12, struct.pack("<HHBBBB", a, e, 1, 1, op, 0)))[0]["data"]
        cp = struct.unpack_from("<I", d)[0]
        desc = f"{what} ${a:04X}" + (f"-${e:04X}" if e != a else "") + \
            (f" ({self.label(a)})" if self.label(a) else "")
        if condition:
            c = condition.encode()
            try:
                self.bin((0x22, struct.pack("<IB", cp, len(c)) + c))
            except Error:
                self.bin((0x13, struct.pack("<I", cp)))
                raise Error(f"VICE refused the condition {condition!r} (its syntax: 'A == $03', "
                            "'X != 0', '@io:$d012 == $30', joined with && and ||)")
            desc += f" if {condition}"
        self.bps.append({"id": self.next_id, "cps": [cp], "what": desc, "place": f"${a:04X}" + (f"-${e:04X}" if e != a else ""),
                         "kind": {"read": "read", "write": "written", "access": "read or written"}.get(what)})
        self.next_id += 1
        return self.t_breakpoint("list")

    def t_wait_for_stop(self, timeout_ms=5000):
        st = self.ctl(op="wait_stop", timeout=max(0, min(int(timeout_ms), 120000)))
        return json.dumps(self.report(st), indent=1)

    def t_continue(self):
        st = self.ctl(op="status")
        if st["state"] != "stopped":
            return json.dumps({"state": "running", "note": "it was running already"})
        if self.unfinished:         # else VICE stops once more where that step would have ended: one plain step replaces it
            self.unfinished = False
            st = self.ctl(op="resume", type=0x71, body=struct.pack("<BH", False, 1).hex(), wait=5)
            if st["state"] != "stopped" or st.get("checkpoint") is not None:
                return json.dumps(self.report(st))
        return json.dumps(self.report(self.ctl(op="resume", type=0xAA, wait=0.3)))

    def t_pause(self):
        return json.dumps(self.report(self.ctl(op="pause")), indent=1)

    def t_step(self, count=1, mode="into"):
        if mode not in ("into", "over", "out"):
            raise Error("mode: into, over or out")
        if self.ctl(op="status")["state"] != "stopped":
            raise Error("the C64 is running: pause first (or set a breakpoint)")
        n = max(1, min(int(count), 1000))
        if mode == "out":
            st = None
            for _ in range(n):
                st = self.ctl(op="resume", type=0x73, wait=5)
                if st["state"] != "stopped":
                    break
        else:
            st = self.ctl(op="resume", type=0x71, body=struct.pack("<BH", mode == "over", n).hex(), wait=5)
        self.unfinished = mode != "into" and (st["state"] != "stopped" or st.get("checkpoint") is not None)
        return json.dumps(self.report(st), indent=1)

    def t_history(self, count=32):
        n = max(1, min(int(count), 1000))
        return self.text(f"chis {n}").strip() or "(no history)"

    def t_start_program(self, path=None, labels=None, break_at="main", timeout_ms=20000):
        """load and run a program again (VICE's autostart: reset, LOAD, RUN), stop at break_at"""
        prg = os.path.abspath(path) if path else self.ctl(op="status").get("prg")
        if not prg or not os.path.exists(prg):
            raise Error(f"no program {prg!r}: give path")
        notes = []
        lf = labels or (self.label_file if not path else None) or \
            (os.path.splitext(prg)[0] + ".lbl" if os.path.exists(os.path.splitext(prg)[0] + ".lbl") else None)
        if lf:
            notes.append(self.t_load_labels(lf))
        cp = None
        if break_at and break_at != "none":
            a = self.addr(break_at)
            cp = struct.unpack_from("<I", self.bin((0x12, struct.pack("<HHBBBB", a, a, 1, 1, 4, 0)))[0]["data"])[0]
            self.bps.append({"id": 0, "cps": [cp], "what": f"start_program: {break_at}"})
        name = prg.encode()
        st = self.ctl(op="resume", type=0xDD, body=(struct.pack("<BHB", 1, 0, len(name)) + name).hex(),
                      wait=timeout_ms / 1000 if cp is not None else 0.3)
        notes.insert(0, f"autostart {prg}")
        # VICE's autostart switches warp on and at its end back to what it found: during another
        # autostart (make mcp's own, still loading) that was warp - so: off here, always
        self.text("warp off")
        out = self.report(st)
        if cp is not None:
            self.bps = [b for b in self.bps if b["id"] != 0]
            self.bin((0x13, struct.pack("<I", cp)))
            out.pop("breakpoint", None)
            if st["state"] != "stopped":
                notes.append(f"{break_at} was not reached within {timeout_ms} ms (the C64 runs)")
        out["notes"] = notes
        return json.dumps(out, indent=1)

    LEAVE = ("x", "exit", "g", "goto", "z", "step", "n", "next", "ret", "return", "q", "quit",
             "reset", "autostart", "autoload", "keybuf")
    CHECKPOINTS = ("break", "bk", "watch", "w", "trace", "tr", "until", "un", "delete", "del",
                   "cond", "enable", "en", "disable", "dis", "ignore")

    def state_file(self, path):
        if path and not os.path.isabs(path):
            raise Error("path: a full path, please")
        return path or os.path.join(KIT, "build", "mcp", "freeze.vsf")

    @staticmethod
    def whole_state(path):
        """a VICE snapshot of x64sc whose modules end where the file ends (snapshot.c): VICE itself stops in the middle
        of a bad file and leaves half a machine"""
        with open(path, "rb") as f:
            d = f.read()
        if d[:19] != b"VICE Snapshot File\x1a" or d[21:37].rstrip(b"\0") != b"C64SC":
            return False
        i = 37 + (21 if d[37:50] == b"VICE Version\x1a" else 0)
        n = 0
        while i + 22 <= len(d):
            size = struct.unpack_from("<I", d, i + 18)[0]
            if size < 22:
                return False
            i, n = i + size, n + 1
        return n > 0 and i == len(d)

    def t_freeze(self, path=None):
        """VICE's own snapshot; its command takes 255 characters for a name: written in the kit, then moved"""
        path, tmp = self.state_file(path), "build/mcp/state.tmp"
        full = os.path.join(KIT, tmp)
        if not os.path.isdir(os.path.dirname(path)):
            raise Error(f"the folder {os.path.dirname(path)} does not exist")
        if os.path.exists(full):
            os.unlink(full)
        self.bin((0x41, bytes([0, 0, len(tmp)]) + tmp.encode()))
        if not os.path.exists(full) or not self.whole_state(full):
            raise Error("VICE could not save its state")
        shutil.move(full, path)
        return json.dumps(dict(self.report(self.ctl(op="status")), saved=path, bytes=os.path.getsize(path)))

    def t_restore(self, path=None):
        path, tmp = self.state_file(path), "build/mcp/state.tmp"
        try:
            good = self.whole_state(path)
        except FileNotFoundError:
            raise Error(f"{path} does not exist: freeze first")
        if not good:
            raise Error(f"{path} is no whole state file of VICE (x64sc)")
        full = os.path.join(KIT, tmp)
        shutil.copyfile(path, full)
        try:
            self.bin((0x42, bytes([len(tmp)]) + tmp.encode()))
        finally:
            os.unlink(full)
        return json.dumps(dict(self.report(self.ctl(op="status")), restored=path))

    def t_monitor(self, command):
        w = command.split()[0].lower() if command.split() else ""
        if w in self.LEAVE:
            raise Error("use continue / step / start_program / type_text / quit for that")
        if w in self.CHECKPOINTS:
            raise Error("use the breakpoint tool (it keeps the list and removes them at the end)")
        return self.text(command).strip() or "(no output)"

    def t_quit(self):
        self.ctl(op="quit")
        self.f = None
        return "VICE is closing"


FLAGS = {"N": 0x80, "V": 0x40, "D": 8, "I": 4, "Z": 2, "C": 1}
REGISTERS = ["PC", "A", "X", "Y", "SP"] + list(FLAGS)
ADDR = {"type": "string", "description": "$0801, 0x0801, 0801h, #2049 or a label (main)"}
BANK = {"type": "string", "description": "cpu (default: what the CPU sees), ram, rom, io, cart"}
TOOLS = [
    ("status", "State (running or stopped at ...), registers when stopped, breakpoints, labels.", {}),
    ("screen_text", "The text screen, read from the C64's memory where the VIC-II takes it "
     "($D018/$DD00; upper or lower case set). Reverse characters are shown as normal ones, "
     "graphics characters as ▒.", {}),
    ("screenshot", "A PNG of the screen.", {"path": {"type": "string", "description": "where to save it"}}),
    ("type_text", "Type text through the keyboard buffer, as the KERNAL reads it (BASIC, cc65's "
     "cgetc): upper case comes out shifted; \\n = RETURN. For programs that scan the keyboard "
     "themselves use press_key.", {"text": {"type": "string"}}, ["text"]),
    ("press_key", "Press a key in the keyboard matrix: a character, a name (return space del inst "
     "home clr up down left right f1-f8 runstop restore ctrl cbm shift pound leftarrow uparrow) or "
     "combinations with + (runstop+restore, shift+cbm, ctrl+a). '←' (leftarrow) is ESC in FujiNet CONFIG.",
     {"key": {"type": "string"}, "frames": {"type": "integer", "description": "how long (3)"}}, ["key"]),
    ("joystick", "Move a joystick (up/down/left/right/up+left/none) and/or press fire.",
     {"direction": {"type": "string"}, "fire": {"type": "boolean"},
      "frames": {"type": "integer", "description": "how long (10)"},
      "port": {"type": "integer", "description": "1 or 2 (2, as most games)"}}),
    ("run_frames", "Let the C64 run about N frames (50 = 1 s PAL; VICE runs at real speed).",
     {"frames": {"type": "integer"}}),
    ("registers", "PC A X Y SP flags, raster line, $01 and the next instruction.", {}),
    ("set_register", "Set a register or a flag (0 or 1) while stopped. With PC the program goes on somewhere else, e.g. behind "
     "an instruction to leave it out once; the stack stays as it is.",
     {"name": {"type": "string", "enum": REGISTERS}, "value": ADDR}, ["name", "value"]),
    ("chips", "What is in the VIC-II, the SID, the CIAs and the processor port, with its meaning (JSON). The SID, the raster "
     "interrupt's line, the CIAs' interrupt masks and the timers' start values cannot be read back through read_memory.", {}),
    ("read_memory", "A hex dump.", {"addr": ADDR, "length": {"type": "integer", "description": "bytes (64)"},
                                    "bank": BANK}, ["addr"]),
    ("write_memory", "Write bytes.", {"addr": ADDR, "data": {"type": "string", "description": "hex, e.g. 'a9 00'"},
                                      "bank": BANK}, ["addr", "data"]),
    ("disassemble", "Disassemble from an address (default PC), with the program's labels.",
     {"addr": ADDR, "count": {"type": "integer", "description": "instructions (16)"}}),
    ("breakpoint", "Breakpoints: add with addr (execution) or watch ('read:ADDR', 'write:ADDR', "
     "'access:ADDR', ranges 'write:$D020-$D021'), optionally a condition in VICE's syntax ('A == $03', "
     "'X != 0', '@io:$d012 == $30', && ||); remove by index; clear; list.",
     {"action": {"type": "string", "enum": ["add", "remove", "clear", "list"]}, "addr": ADDR,
      "end": {"type": "string", "description": "end of an address range"},
      "watch": {"type": "string"}, "condition": {"type": "string"}, "index": {"type": "integer"}}, ["action"]),
    ("wait_for_stop", "Wait until a breakpoint stops the C64.", {"timeout_ms": {"type": "integer"}}),
    ("continue", "Let the stopped C64 run on.", {}),
    ("pause", "Stop the C64.", {}),
    ("step", "Execute instructions while stopped: into (one instruction), over (a JSR as one), "
     "out (until the RTS of this subroutine).",
     {"count": {"type": "integer"}, "mode": {"type": "string", "enum": ["into", "over", "out"]}}),
    ("history", "The last executed instructions with registers (VICE's chis).",
     {"count": {"type": "integer", "description": "(32)"}}),
    ("load_labels", "Labels for disassembly, breakpoints and addresses: a ca65/ld65 label file "
     "(cl65 -Ln NAME.lbl; the kit's make writes build/NAME.lbl).", {"path": {"type": "string"}}, ["path"]),
    ("start_program", "Load and run the program again (VICE's autostart: reset, LOAD, RUN; default "
     "the program of make mcp), with its labels (NAME.lbl next to it), stopped at break_at "
     "(default main; 'none' = just run).",
     {"path": {"type": "string"}, "labels": {"type": "string"}, "break_at": {"type": "string"},
      "timeout_ms": {"type": "integer"}}),
    ("freeze", "Save the whole C64 in a file: memory, registers, chips, the picture's position. It stays running or stopped as "
     "it was. Not in it: what is on the disks, and the FujiNet's connections.",
     {"path": {"type": "string", "description": "full path (default: the kit's build/mcp/freeze.vsf)"}}),
    ("restore", "Bring back what freeze saved, also in a VICE started later. Breakpoints stay as they are now.",
     {"path": {"type": "string"}}),
    ("monitor", "Any other command of VICE's monitor (e.g. 'io d000', 'io dc00', 'sidefx', 'bank', "
     "'m 0400 0427', 'hunt 0801 9fff 20 d2 ff', 'screen').", {"command": {"type": "string"}}, ["command"]),
    ("quit", "Close VICE.", {}),
]


def tool_list():
    out = []
    for t in TOOLS:
        schema = {"type": "object", "properties": t[2]}
        if len(t) > 3:
            schema["required"] = t[3]
        out.append({"name": t[0], "description": t[1], "inputSchema": schema})
    return out


def main():
    s = Session()
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue
        if method == "initialize":
            res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", PROTO),
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "c64", "version": "0.1"},
                   "instructions": "C64 in VICE (x64sc) with FujiNet-PC. Start it first: make mcp "
                                   "[PRG=...] in the kit."}
        elif method == "tools/list":
            res = {"tools": tool_list()}
        elif method == "tools/call":
            p = msg.get("params", {})
            fn = getattr(s, "t_" + p.get("name", ""), None)
            try:
                if fn is None:
                    raise Error(f"unknown tool {p.get('name')}")
                r = fn(**(p.get("arguments") or {}))
                res = {"content": r if isinstance(r, list) else [{"type": "text", "text": r}]}
            except Error as e:
                res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
            except Exception as e:          # a tool must not end the server
                res = {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
        elif method == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": method}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)


if __name__ == "__main__":
    main()
