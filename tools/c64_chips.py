"""What is in the VIC-II, the SID, the two CIAs and the processor port, with its meaning (c64_mcp.py's tool "chips").

The SID's registers can only be written; VICE's monitor gives the last value written there (sid.c, sid_peek). The raster line
of the interrupt, the CIAs' interrupt masks and the timers' start values cannot be read on a C64 either: they come from
VICE's "io" command. Nothing here has a side effect (reading $D01E, $D01F, $DC0D on a C64 clears them).
Bits: Commodore 64 Programmer's Reference Guide PDF p.220 (envelope times), 343-353, 484 (pitch); 64 Intern p.384-387 (VIC-II),
403-406 (SID), 485-488 (CIA)."""
import re

CLOCK = 985248                              # PAL
COLOURS = [("black", "#000000"), ("white", "#FFFFFF"), ("red", "#68372B"), ("cyan", "#70A4B2"), ("purple", "#6F3D86"),
           ("green", "#588D43"), ("blue", "#352879"), ("yellow", "#B8C76F"), ("orange", "#6F4F25"), ("brown", "#433900"),
           ("light red", "#9A6759"), ("dark grey", "#444444"), ("grey", "#6C6C6C"), ("light green", "#9AD284"),
           ("light blue", "#6C5EB5"), ("light grey", "#959595")]
ATTACK = "2 ms,8 ms,16 ms,24 ms,38 ms,56 ms,68 ms,80 ms,100 ms,250 ms,500 ms,800 ms,1 s,3 s,5 s,8 s".split(",")
DECAY = "6 ms,24 ms,48 ms,72 ms,114 ms,168 ms,204 ms,240 ms,300 ms,750 ms,1.5 s,2.4 s,3 s,9 s,15 s,24 s".split(",")


def bits(v, names, none="-"):
    """names: [(mask, text)]"""
    return ", ".join(t for m, t in names if v & m) or none


def which(v, none="none"):
    """the sprites whose bits are set"""
    return "sprite " + ", ".join(str(i) for i in range(8) if v >> i & 1) if v else none


def row(name, address, value, means, digits=2, **more):
    """address: a number, or (first, last) for a value in two registers"""
    first, last = (address, None) if isinstance(address, int) else address
    return {"name": name, "address": f"${first:04X}", **({"last": f"${last:04X}"} if last else {}), "value": f"${value:0{digits}X}",
            "means": means, **more}


def vic_base(cia2):
    """where the VIC-II's 16 KB begin: the two lines of CIA 2's port A, upside down (an input reads as 1)"""
    return (~(cia2[0] | ~cia2[2] & 0xFF) & 3) * 0x4000


def mode(v11, v16):
    m = v11 >> 4 & 6 | v16 >> 4 & 1
    return ("characters", "characters in several colours", "bitmap", "bitmap in several colours", "characters with four backgrounds",
            "not a valid mode: black", "not a valid mode: black", "not a valid mode: black")[m]


def vic(d, dump, base):
    line = d[0x12] | (d[0x11] & 0x80) << 1
    m = re.search(r"IRQ:\s*(\d+)", dump)
    irq = int(m[1]) if m else None
    c11, c16, c18 = d[0x11] & 0x7F, d[0x16] & 0x1F, d[0x18] & 0xFE
    screen, chars = base + (c18 >> 4) * 0x400, base + (c18 >> 1 & 7) * 0x800
    bitmap = c11 & 0x20
    rom = not bitmap and base in (0, 0x8000) and c18 >> 1 & 7 in (2, 3)
    out = [row("RASTER", (0xD011, 0xD012), line, f"the beam draws line {line}", 3, read=True, title="read: the line of this moment")]
    out.append(row("SCROLY", 0xD011, c11, ", ".join(["picture on" if c11 & 0x10 else "picture off", mode(c11, c16),
                                                     "25 rows" if c11 & 8 else "24 rows", f"{c11 & 7} lines down (3 is normal)"])))
    if irq is not None:
        out.append(row("RASTER IRQ", (0xD011, 0xD012), irq, f"line {irq}: " + ("a PAL picture ends at 311, it never comes (bit 7 of $D011)" if irq > 311
                       else "the interrupt comes there" if d[0x1A] & 1 else "but this interrupt is off"), 3, title="written: reading these addresses gives the beam's line"))
    out.append(row("SCROLX", 0xD016, c16, ", ".join(["40 columns" if c16 & 8 else "38 columns", f"{c16 & 7} pixels to the right"])))
    out.append(row("VMCSB", 0xD018, c18, f"screen at ${screen:04X}, " + (f"bitmap at ${base + (c18 >> 3 & 1) * 0x2000:04X}" if bitmap
                   else f"characters at ${chars:04X}" + (" (the ROM's)" if rom else ""))))
    irqs = [(1, "raster line"), (2, "a sprite touched the background"), (4, "two sprites touched"), (8, "light pen")]
    out.append(row("VICIRQ", 0xD019, d[0x19] & 0x8F, "happened: " + bits(d[0x19], irqs, "nothing"), read=True))
    out.append(row("IRQMASK", 0xD01A, d[0x1A] & 15, "interrupts: " + bits(d[0x1A], irqs, "all off")))
    for i, (name, what) in enumerate((("EXTCOL", "border"), ("BGCOL0", "background"), ("BGCOL1", "background 1"),
                                      ("BGCOL2", "background 2"), ("BGCOL3", "background 3"))):
        out.append(colour(name, 0xD020 + i, d[0x20 + i], what))
    return out, screen


def colour(name, address, v, what):
    text, rgb = COLOURS[v & 15]
    return {**row(name, address, v & 15, f"{what}: {text}", 1), "colour": rgb}


def sprites(d, pointers, base):
    out = [row("SPENA", 0xD015, d[0x15], "on: " + which(d[0x15]))]
    for i in range(8):
        if not d[0x15] >> i & 1:
            continue
        x, y = d[2 * i] | (d[0x10] >> i & 1) << 8, d[2 * i + 1]
        far = " (its ninth bit is in $D010)" if x > 255 else ""
        # the first picture column is 24 (31 with 38 columns), the first line 50 (Programmer's Reference Guide PDF p.177-183)
        hidden = " - outside the picture" if x >= 344 or not x and not d[0x1D] >> i & 1 or y >= 250 or y < 30 and not d[0x17] >> i & 1 else ""
        out.append(row(f"SP{i}X", 0xD000 + 2 * i, x, f"from the left{far}{hidden}", 3 if x > 255 else 2))
        out.append(row(f"SP{i}Y", 0xD001 + 2 * i, y, "from the top"))
        out.append(row(f"SP{i} DATA", pointers[0] + i, pointers[1][i], f"its picture is at ${base + pointers[1][i] * 64:04X}",
                       title="not a register: a byte behind the screen's 1000 characters"))
        out.append(colour(f"SP{i}COL", 0xD027 + i, d[0x27 + i], "colour"))
    out.append(row("MSIGX", 0xD010, d[0x10], "256 further right: " + which(d[0x10])))
    out.append(row("XXPAND", 0xD01D, d[0x1D], "double width: " + which(d[0x1D])))
    out.append(row("YXPAND", 0xD017, d[0x17], "double height: " + which(d[0x17])))
    out.append(row("SPBGPR", 0xD01B, d[0x1B], "behind the characters: " + which(d[0x1B])))
    out.append(row("SPMC", 0xD01C, d[0x1C], "in several colours: " + which(d[0x1C])))
    out.append(colour("SPMC0", 0xD025, d[0x25], "shared colour 1"))
    out.append(colour("SPMC1", 0xD026, d[0x26], "shared colour 2"))
    clear = "collected until the program reads it"
    out.append(row("SPSPCL", 0xD01E, d[0x1E], "touched each other: " + which(d[0x1E]), read=True, title=clear))
    out.append(row("SPBGCL", 0xD01F, d[0x1F], "touched the background: " + which(d[0x1F]), read=True, title=clear))
    return out


def control(v, n):
    """a voice's control register; the wave's bits, then what else"""
    wave = [t for m, t in ((0x10, "triangle"), (0x20, "sawtooth"), (0x40, "pulse"), (0x80, "noise")) if v & m]
    before = (3, 1, 2)[n - 1]
    out = [" and ".join(wave) if wave else "no wave: silent", "key down (attack, decay, sustain)" if v & 1 else "key up (release)"]
    out += [f"in step with voice {before}"] if v & 2 else []
    out += [f"ring with voice {before}" + ("" if v & 0x10 else " (only heard with triangle)")] if v & 4 else []
    return ", ".join(out + (["stopped (test bit)"] if v & 8 else []))


def sid(s):
    out = []
    for n in (1, 2, 3):
        o = 7 * (n - 1)
        a, freq, width, ctl = 0xD400 + o, s[o] | s[o + 1] << 8, (s[o + 2] | s[o + 3] << 8) & 0xFFF, s[o + 4]
        out.append(row(f"FREQ{n}", (a, a + 1), freq, f"{freq * CLOCK / 16777216:.0f} Hz (PAL)", 4))
        out.append(row(f"PW{n}", (a + 2, a + 3), width, f"pulse: {width / 40.96:.0f} % of the wave is high"
                       + ("" if ctl & 0x40 else " (this voice has no pulse now)"), 3))
        out.append(row(f"VCREG{n}", a + 4, ctl, control(ctl, n)))
        out.append(row(f"ATDCY{n}", a + 5, s[o + 5], f"attack {ATTACK[s[o + 5] >> 4]}, decay {DECAY[s[o + 5] & 15]}"))
        out.append(row(f"SUREL{n}", a + 6, s[o + 6], f"sustain {s[o + 6] >> 4} of 15, release {DECAY[s[o + 6] & 15]}"))
    cut, res, vol = s[0x16] << 3 | s[0x15] & 7, s[0x17], s[0x18]
    out.append(row("CUTOFF", (0xD415, 0xD416), cut, f"the filter's frequency: {cut} of 2047", 3))
    through = [t for m, t in ((1, "voice 1"), (2, "voice 2"), (4, "voice 3"), (8, "external input")) if res & m]
    out.append(row("RESON", 0xD417, res, "through the filter: " + (", ".join(through) or "nothing") + f"; resonance {res >> 4} of 15"))
    kind = [t for m, t in ((0x10, "low-pass"), (0x20, "band-pass"), (0x40, "high-pass")) if vol & m]
    out.append(row("SIGVOL", 0xD418, vol, ", ".join([f"volume {vol & 15} of 15" if vol & 15 else "volume 0: silent",
                                                     "filter: " + (" and ".join(kind) if kind else "off")]
                                                    + (["voice 3 is not heard"] if vol & 0x80 else []))))
    return out


def times(cycles):
    hz = CLOCK / (cycles + 1)
    return f"{cycles + 1} cycles, " + (f"{hz:.0f} times a second" if hz >= 10 else f"{1000 / hz:.0f} ms")


def cia(c, dump, base, second):
    def latch(t, now):
        m = re.search(rf"Timer {t}: [0-9a-f]+ \(latched ([0-9a-f]+)\)", dump)
        return int(m[1], 16) if m else now
    ta, tb = latch("A", c[4] | c[5] << 8), latch("B", c[6] | c[7] << 8)
    cra, crb = c[14], c[15]
    m = re.search(r"\(mask: ([0-9a-f]{2})\)", dump)
    t = "written: reading gives the timer's value of this moment"
    pin = "outputs: "
    out = []
    if second:
        v = vic_base(c)
        out.append(row("PRA", base, c[0], f"the VIC-II sees ${v:04X}-${v + 0x3FFF:04X}; serial bus: "
                       + bits(c[0], [(8, "ATN"), (0x10, "CLOCK"), (0x20, "DATA")], "nothing") + " pulled low"))
        out.append(row("PRB", base + 1, c[1], "user port"))
    else:
        up = lambda v: bits(~v, [(1, "up"), (2, "down"), (4, "left"), (8, "right"), (16, "fire")], "nothing")
        out.append(row("PRA", base, c[0], "keyboard columns" + (f"; as joystick 2: {up(c[0])}" if ~c[0] & 31 else "")))
        out.append(row("PRB", base + 1, c[1], "keyboard rows" + (f"; as joystick 1: {up(c[1])}" if ~c[1] & 31 else ""), read=True))
    out.append(row("DDRA", base + 2, c[2], pin + (", ".join(f"bit {i}" for i in range(8) if c[2] >> i & 1) if c[2] != 0xFF else "all")
                   if c[2] else "all inputs"))
    out.append(row("DDRB", base + 3, c[3], pin + (", ".join(f"bit {i}" for i in range(8) if c[3] >> i & 1) if c[3] != 0xFF else "all")
                   if c[3] else "all inputs"))
    out.append(row("TIMER A", (base + 4, base + 5), ta, "starts at " + times(ta) if not cra & 0x20 else "counts the CNT pin", 4, title=t))
    source = ("", "counts the CNT pin", f"counts timer A: {(tb + 1)} times", "counts timer A while CNT is high")[crb >> 5 & 3]
    out.append(row("TIMER B", (base + 6, base + 7), tb, source or "starts at " + times(tb), 4, title=t))
    if m:
        out.append(row("ICR", base + 13, int(m[1], 16), ("NMI" if second else "interrupt") + ": " + bits(int(m[1], 16), [
            (1, "timer A"), (2, "timer B"), (4, "alarm"), (8, "serial register"), (16, "FLAG pin")], "all off"),
            title="written: the mask. Reading gives what happened, and clears it"))
    for name, a, v in (("CRA", base + 14, cra), ("CRB", base + 15, crb)):
        out.append(row(name, a, v, f"timer {name[2]} " + ("runs" if v & 1 else "stands still") + (", once" if v & 8 else ", again and again")))
    return out


def port(direction, v):
    """what the processor sees, without a cartridge"""
    v |= ~direction & 7
    basic, kernal, io = v & 3 == 3, v & 2, v & 3 and v & 4
    chars = v & 3 and not v & 4
    return ", ".join(["BASIC" if basic else "RAM at $A000", "KERNAL" if kernal else "RAM at $E000",
                      "chips at $D000" if io else "character ROM at $D000" if chars else "RAM at $D000"])


def describe(d, s, c1, c2, pointers, dumps, regs):
    """[{name, does, registers: [{name, address, value, means}]}]; dumps: the texts of io d000, io dc00, io dd00"""
    base = vic_base(c2)
    rows, _ = vic(d, dumps[0], base)
    out = [("VIC-II", "picture and colours", rows, False), ("Sprites", "the VIC-II's eight movable pictures", sprites(d, pointers, base), False),
           ("SID", "sound: these registers can only be written", sid(s), False)]
    if "01" in regs:
        out.append(("Processor port", "what the 6510 sees", [row("R6510", 1, regs["01"] & 0x3F, port(regs.get("00", 0x2F), regs["01"]))], True))
    out.append(("CIA 1", "keyboard, joysticks, the system's interrupt", cia(c1, dumps[1], 0xDC00, False), True))
    out.append(("CIA 2", "VIC bank, serial bus, user port, NMI", cia(c2, dumps[2], 0xDD00, True), True))
    return [{"name": n, "does": w, **({"closed": True} if closed else {}), "registers": r} for n, w, r, closed in out]


def screen_address(d, c2):
    """where the text screen begins (the sprite pointers are 1016 bytes further)"""
    return vic_base(c2) + (d[0x18] >> 4) * 0x400
