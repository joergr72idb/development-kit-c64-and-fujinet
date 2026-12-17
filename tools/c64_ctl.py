#!/usr/bin/env python3
"""c64_ctl.py [--hidden] [--port N] -- X64SC ARGS... - VICE with a control socket (make mcp).

For tools/c64_mcp.py, the MCP server for an AI agent. Runs x64sc with its binary monitor on
127.0.0.1:PORT and its text monitor on PORT+1, holds both connections (VICE takes one client
each, so nobody else gets in) and offers build/mcp/ctl.sock (a UNIX socket, owner-only, one client
at a time):

- Binary monitor: any command stops the C64 (event "stopped"), EXIT lets it run on (event
  "resumed"); a checkpoint (breakpoint) that is hit sends "stopped" as well.
- While the C64 runs, a request stops it, runs its commands and lets it run on: milliseconds of
  real time, no emulated time.
- Text monitor: commands without a binary equivalent (disassembly with labels, the CPU history,
  io, ...). It is only used while stopped: on every stop VICE prints a register line and a prompt
  there, drained before each command.

Requests and answers are one line of JSON each:
  {"op": "status"}                          running|stopped, PC and the checkpoint of the last stop
  {"op": "bin", "cmds": [[type, "hex body"], ...]}   binary commands (none that resume);
                                            answer "out": [{"type", "err", "body", "extra"}]
  {"op": "resume", "type": t, "body": hex, "wait": s}   EXIT, ADVANCE, UNTIL RETURN, AUTOSTART,
                                            RESET: running again or stopped again?
  {"op": "text", "cmd": "d 0801 0830"}      a text monitor command; answer "out"
  {"op": "pause"} / {"op": "wait_stop", "timeout": ms}
  {"op": "quit"}
When the client goes, all checkpoints are deleted and a stopped C64 runs on.
"""
import json
import os
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(KIT, "build", "mcp")
SOCK = os.path.join(DIR, "ctl.sock")
EVENT = 0xFFFFFFFF
RESUMING = (0xAA, 0x71, 0x73, 0xCC, 0xDD, 0xBB)     # exit, advance, until return, reset, autostart, quit
ANSWER = {0x12: 0x11, 0x32: 0x31}                   # checkpoint set -> checkpoint info, regs set -> info
PROMPT = re.compile(rb"\(C:\$[0-9a-f]{4}\) $")


class Vice:
    def __init__(self, cmd, hidden, port):
        self.cmd, self.hidden, self.port = cmd, hidden, port
        self.cv = threading.Condition()
        self.lock = threading.Lock()                 # one binary command at a time
        self.p = None

    # ---- start -------------------------------------------------------------------------------

    def start(self):
        for port in (self.port, self.port + 1):
            probe = socket.socket()
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                sys.exit(f"c64_ctl: port {port} is in use (another VICE?) - make mcp MCP_PORT=...")
            finally:
                probe.close()
        env = dict(os.environ)
        if env.get("BRIDGE_LIBPATH") and env.get("BRIDGE_DIR"):   # macOS strips DYLD_* (SIP)
            env[env["BRIDGE_LIBPATH"]] = env["BRIDGE_DIR"]
        args = ["-binarymonitor", "-binarymonitoraddress", f"ip4://127.0.0.1:{self.port}",
                "-remotemonitor", "-remotemonitoraddress", f"ip4://127.0.0.1:{self.port + 1}"]
        if self.hidden:                 # sdl sound with SDL's dummy audio hangs VICE (CLAUDE.md)
            env.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
            args += ["-sounddev", "dummy"]
        self.log = open(os.path.join(DIR, "vice.log"), "a")
        self.p = subprocess.Popen(self.cmd + args, cwd=KIT, env=env,
                                  stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        self.b = self.connect(self.port)
        self.t = self.connect(self.port + 1)
        self.rid = 0
        self.answers = {}               # request id -> list of (type, err, body)
        self.stopped = False
        self.stops = 0                  # stopped events so far
        self.pc = None
        self.hit = None                 # checkpoint number of the last stop
        self.jam = False
        self.closed = False
        threading.Thread(target=self.reader, daemon=True).start()

    def connect(self, port):
        end = time.time() + 30
        while True:
            try:
                return socket.create_connection(("127.0.0.1", port), timeout=10)
            except OSError:
                if time.time() > end or self.p.poll() is not None:
                    raise RuntimeError(f"VICE's monitor on port {port} did not come up (build/mcp/vice.log)")
                time.sleep(0.1)

    def alive(self):
        return self.p is not None and self.p.poll() is None and not self.closed

    # ---- binary monitor ------------------------------------------------------------------------

    def recv(self, n):
        b = b""
        while len(b) < n:
            d = self.b.recv(n - len(b))
            if not d:
                raise OSError("closed")
            b += d
        return b

    def reader(self):
        self.b.settimeout(None)
        try:
            while True:
                stx, api, ln, rtype, err, rid = struct.unpack("<BBIBBI", self.recv(12))
                body = self.recv(ln)
                with self.cv:
                    if rid == EVENT:
                        if rtype == 0x62:
                            self.stopped, self.pc = True, struct.unpack("<H", body[:2])[0]
                            self.stops += 1
                        elif rtype == 0x63:
                            self.stopped, self.hit, self.jam = False, None, False
                        elif rtype == 0x11:
                            self.hit = struct.unpack("<I", body[:4])[0]
                        elif rtype == 0x61:
                            self.jam = True
                    else:
                        self.answers.setdefault(rid, []).append((rtype, err, body))
                    self.cv.notify_all()
        except OSError:
            with self.cv:
                self.closed = True
                self.cv.notify_all()

    def wait(self, cond, timeout):
        end = time.time() + timeout
        with self.cv:
            while not cond():
                left = end - time.time()
                if left <= 0 or not self.alive():
                    return cond()
                self.cv.wait(min(left, 0.2))
            return True

    def send(self, ctype, body=b"", timeout=10):
        """one binary command; its answer (and the answers before it with the same id)"""
        with self.lock:
            self.rid += 1
            rid = self.rid
            self.b.sendall(struct.pack("<BBIIB", 2, 2, len(body), rid, ctype) + body)
            want = ANSWER.get(ctype, ctype)

            def done():
                return any(t == want or e for t, e, _ in self.answers.get(rid, []))
            if not self.wait(done, timeout):
                raise RuntimeError(f"no answer from VICE to command {ctype:#x}")
            with self.cv:
                got = self.answers.pop(rid)
            *extra, (rtype, err, data) = got
            return {"type": rtype, "err": err, "body": data.hex(),
                    "extra": [{"type": t, "body": d.hex()} for t, _, d in extra]}

    def stop(self):
        """stop the C64 (any command does); True if it was running"""
        if self.stopped:
            return False
        n = self.stops
        self.send(0x81)                                   # ping
        self.wait(lambda: self.stops > n, 2)
        return True

    def go(self):
        self.send(0xAA)
        self.wait(lambda: not self.stopped, 2)

    def bin(self, cmds):
        for t, _ in cmds:
            if t in RESUMING:
                raise ValueError(f"command {t:#x} resumes the C64: use resume")
        was_running = self.stop()
        try:
            return [self.send(t, bytes.fromhex(b or "")) for t, b in cmds]
        finally:
            if was_running:
                self.go()

    def resume(self, ctype, body, wait):
        # a command to a running C64 stops it first (a "stopped" event of its own, then the
        # answer, then "resumed"): stop it here, so only a stop after the command counts
        self.stop()
        n = self.stops
        out = self.send(ctype, bytes.fromhex(body or ""))
        if out["err"]:
            raise RuntimeError(f"VICE refused command {ctype:#x} (error {out['err']:#x})")
        self.wait(lambda: self.stops > n and self.stopped, wait)
        return self.state()

    # ---- text monitor --------------------------------------------------------------------------

    def drain(self):
        while select.select([self.t], [], [], 0)[0]:
            if not self.t.recv(65536):
                raise OSError("text monitor closed")

    def text(self, line, timeout=10):
        was_running = self.stop()
        try:
            time.sleep(0.02)
            self.drain()
            self.t.sendall(line.encode("latin1") + b"\n")
            buf, end = b"", time.time() + timeout
            while not PROMPT.search(buf):
                left = end - time.time()
                if left <= 0 or not select.select([self.t], [], [], left)[0]:
                    buf += b"\n(no prompt from VICE's monitor)"
                    break
                d = self.t.recv(65536)
                if not d:
                    break
                buf += d
            return PROMPT.sub(b"", buf).decode("latin1")
        finally:
            if was_running:
                self.go()

    # ---- the rest ------------------------------------------------------------------------------

    def state(self):
        s = {"ok": True, "state": "stopped" if self.stopped else "running",
             "prg": os.environ.get("MCP_PRG")}
        if self.stopped:
            s["pc"] = self.pc
            if self.hit is not None:
                s["checkpoint"] = self.hit
        if self.jam:
            s["jam"] = True
        return s

    def checkpoints(self):
        out = self.send(0x14)
        return [struct.unpack("<I", bytes.fromhex(e["body"])[:4])[0] for e in out["extra"] if e["type"] == 0x11]

    def cleanup(self):
        if not self.alive():
            return
        was_running = self.stop()
        for n in self.checkpoints():
            self.send(0x13, struct.pack("<I", n))
        if was_running or self.stopped:
            self.go()

    def quit(self):
        if self.alive():
            try:
                self.send(0xBB, timeout=3)
            except (RuntimeError, OSError):
                pass
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(self.p.pid, signal.SIGTERM)
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                os.killpg(self.p.pid, signal.SIGKILL)


def handle(v, req):
    op = req.get("op")
    if op == "status":
        return v.state()
    if op == "bin":
        out = v.bin([(int(t), b) for t, b in req["cmds"]])
        s = v.state()
        s["out"] = out
        return s
    if op == "resume":
        return v.resume(int(req["type"]), req.get("body", ""), req.get("wait", 0.3))
    if op == "text":
        s = {"out": v.text(req["cmd"])}
        s.update(v.state())
        return s
    if op == "pause":
        v.stop()
        return v.state()
    if op == "wait_stop":
        v.wait(lambda: v.stopped, req.get("timeout", 5000) / 1000)
        return v.state()
    if op == "quit":
        v.quit()
        return {"ok": True}
    return {"ok": False, "error": f"unknown op {op!r}"}


def main():
    args = sys.argv[1:]
    if "--" not in args:
        sys.exit(__doc__)
    i = args.index("--")
    opts, cmd = args[:i], args[i + 1:]
    port = int(opts[opts.index("--port") + 1]) if "--port" in opts else 6530
    os.makedirs(DIR, exist_ok=True)
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    v = Vice(cmd, "--hidden" in opts, port)
    v.start()
    srv = socket.socket(socket.AF_UNIX)
    old = os.umask(0o177)
    srv.bind(SOCK)
    os.umask(old)
    os.chmod(SOCK, 0o600)
    srv.listen(1)
    srv.settimeout(0.5)
    print(f"x64sc runs (pid {v.p.pid}), monitors on 127.0.0.1:{port}/{port + 1}; "
          f"control socket {SOCK}", flush=True)

    def stop(signum, frame):
        raise KeyboardInterrupt     # VICE runs in its own session: end it like on Ctrl-C
    signal.signal(signal.SIGTERM, stop)     # kill, an IDE stopping the task
    signal.signal(signal.SIGHUP, stop)      # the terminal was closed
    try:
        while v.alive():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            f = conn.makefile("rw", encoding="latin1")
            try:
                for line in f:
                    try:
                        ans = handle(v, json.loads(line))
                    except Exception as e:      # a bad request must not end the session
                        ans = {"ok": False, "error": f"{type(e).__name__}: {e}"}
                    f.write(json.dumps(ans) + "\n")
                    f.flush()
                    if not v.alive():
                        break
            except (OSError, ValueError):
                pass
            conn.close()
            try:
                v.cleanup()
            except Exception:
                pass
    except KeyboardInterrupt:
        v.quit()
    finally:
        srv.close()
        if os.path.exists(SOCK):
            os.unlink(SOCK)
        if v.p.poll() is None:
            v.quit()
    print("x64sc has ended", flush=True)


if __name__ == "__main__":
    main()
