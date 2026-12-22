#!/usr/bin/env python3
"""Can this kit's emulator and helpers start? Checks that the ports they listen on are free.

  python3 -I tools/portcheck.py [--own REGEX]... [--refuse REGEX WHAT]... PROTO:PORT:WHAT...

PROTO is tcp or udp, WHAT says what uses the port (for the message). A port is taken when it
cannot be bound on 127.0.0.1 or on all addresses. Its holders are found with ss (Linux) or lsof
(macOS) and named with pid and command line. A holder whose command line (or working folder, a
space and command line) matches an --own pattern (a Python regular expression) is fine: a helper of this kit that the
shot uses again. --refuse names a process that must not run at all, whatever ports it holds: a
command line that matches REGEX (e.g. this kit's emulator, whose control socket the shot would
take over); WHAT says what it is. Exit 0 when every port is free or held by such a helper and no
refused process runs, 1 otherwise (a line per holder on stderr), 2 on wrong arguments.

The master copy is the Retro Workbench's kits/tools/portcheck.py; the kits carry their own
copy so that each works alone (make ports). Python 3 standard library only.
"""
import os
import re
import shutil
import socket
import subprocess
import sys


def bindable(proto, port):
    """True when PORT can be bound on 127.0.0.1 and on all addresses (an own listener is gone)."""
    kind = socket.SOCK_STREAM if proto == 'tcp' else socket.SOCK_DGRAM
    for host in ('127.0.0.1', '0.0.0.0'):
        s = socket.socket(socket.AF_INET, kind)
        try:
            if proto == 'tcp':      # a closed connection in TIME_WAIT does not count as taken
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
        except OSError:
            return False
        finally:
            s.close()
    return True


def holders(proto, port):
    """Pids with a socket bound to the local PORT (empty when the system does not say)."""
    pids = set()
    if shutil.which('ss'):
        flags = '-ltnpH' if proto == 'tcp' else '-lunpH'
        out = subprocess.run(['ss', flags, f'sport = :{port}'], capture_output=True, text=True).stdout
        pids.update(int(p) for p in re.findall(r'pid=(\d+)', out))
    elif shutil.which('lsof'):
        spec = f'-iTCP:{port}' if proto == 'tcp' else f'-iUDP:{port}'
        args = ['lsof', '-nP', spec, '-Fpn'] + (['-sTCP:LISTEN'] if proto == 'tcp' else [])
        out = subprocess.run(args, capture_output=True, text=True).stdout
        pid = None
        for line in out.splitlines():
            if line.startswith('p'):
                pid = int(line[1:])
            elif line.startswith('n') and pid:
                local = line[1:].split('->')[0]       # UDP: keep sockets whose own side is it
                if local.endswith(f':{port}'):
                    pids.add(pid)
    return sorted(pids)


def describe(pid):
    """(working folder, command line) of a process, as far as the system tells."""
    args = subprocess.run(['ps', '-o', 'args=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
    cwd = ''
    try:
        cwd = os.readlink(f'/proc/{pid}/cwd')
    except OSError:
        if shutil.which('lsof'):
            out = subprocess.run(['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True, text=True).stdout
            cwd = next((l[1:] for l in out.splitlines() if l.startswith('n')), '')
    return cwd, args


def running(regex):
    """(pid, command line) of this user's processes whose command line matches REGEX."""
    out = subprocess.run(['ps', '-A', '-o', 'pid=,args='], capture_output=True, text=True).stdout
    me = os.getpid()
    found = []
    for line in out.splitlines():
        pid, _, args = line.strip().partition(' ')
        if pid.isdigit() and int(pid) != me and regex.search(args.strip()):
            found.append((int(pid), args.strip()))
    return found


def short(args):
    args = args or '?'
    return args if len(args) <= 120 else args[:117] + '...'


def main(argv):
    own, ports, refuse = [], [], []
    it = iter(argv)
    for a in it:
        try:
            if a == '--own':
                own.append(re.compile(next(it, '')))
                continue
            if a == '--refuse':
                regex, what = next(it, ''), next(it, '')
                if not regex or not what:
                    print('portcheck: --refuse REGEX WHAT', file=sys.stderr)
                    return 2
                refuse.append((re.compile(regex), what))
                continue
        except re.error as e:
            print(f'portcheck: {a}: not a regular expression ({e})', file=sys.stderr)
            return 2
        m = re.fullmatch(r'(tcp|udp):(\d+):(.*)', a)
        if not m:
            print(f'portcheck: {a}: not PROTO:PORT:WHAT (tcp:6128:emulator API)', file=sys.stderr)
            return 2
        ports.append((m.group(1), int(m.group(2)), m.group(3) or 'this kit'))
    if not ports and not refuse:
        print(__doc__.split('\n\n')[1], file=sys.stderr)
        return 2
    taken = 0
    for regex, what in refuse:
        for pid, args in running(regex):
            taken += 1
            print(f'ports: {what} runs already, pid {pid}: {short(args)}', file=sys.stderr)
    for proto, port, what in ports:
        if bindable(proto, port):
            continue
        pids = holders(proto, port)
        foreign = []
        for pid in pids:
            cwd, args = describe(pid)
            if not any(r.search(args) or r.search(f'{cwd} {args}') for r in own):
                foreign.append(f'pid {pid}: {short(args)}')
        if pids and not foreign:
            continue                # only this kit's own helpers: the shot uses them again
        taken += 1
        who = '; '.join(foreign) if foreign else 'a program this user cannot see (another user, or a container)'
        print(f'ports: {proto} {port} ({what}) is taken by {who}', file=sys.stderr)
    if taken:
        print('ports: close or stop that program first (make stop, where the kit has one), or give the kit other ports', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
