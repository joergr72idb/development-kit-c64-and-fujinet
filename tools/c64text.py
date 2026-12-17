"""The C64 text screen as text - shared by c64shot.py (build/shot.txt) and c64_mcp.py (screen_text).

Screen codes mean letters only with the ROM character set. The VIC sees the character ROM at
$1000-$1FFF in banks 0 and 2 (C64 Programmer's Reference Guide p.127); any other character base
is a set in RAM. A program's own set (often letters copied from the ROM plus its own graphics) is
read like the ZX and CPC kits do it: every glyph is compared with the ROM's - a match is that
character, an empty glyph a space, anything else graphics.
"""
import os

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHARGEN = os.path.join(KIT, "opt", "vice", "share", "vice", "C64", "chargen-901225-01.bin")


def screen_char(c, lower, graphics="#"):
    """a screen code as a readable character, for the ROM character set"""
    c &= 0x7F                                       # reverse characters as normal ones
    if c == 0:
        return "@"
    if c <= 26:
        return chr(c + (96 if lower else 64))
    if c < 32:
        return "[£]^_"[c - 27] if graphics == "#" else "[£]↑←"[c - 27]
    if c < 64:
        return chr(c)
    if lower and 65 <= c <= 90:
        return chr(c)
    return " " if c == 96 else graphics


def vic_charset(d018, dd00):
    """(screen base, character set base, is the ROM set, lower case set)"""
    bank = (3 - (dd00 & 3)) * 0x4000
    screen = bank + (d018 >> 4) * 0x400
    charset = bank + ((d018 >> 1) & 7) * 0x800
    rom = bank in (0, 0x8000) and (charset & 0x3FFF) in (0x1000, 0x1800)
    return screen, charset, rom, bool(d018 & 2)


def own_set_chars(ram_set, chargen=CHARGEN, graphics="#"):
    """The 256 characters of a character set in RAM (2048 bytes), matched against the ROM's."""
    try:
        rom = open(chargen, "rb").read()
    except OSError:
        return None
    table = {}
    for setbase, lower in ((0x000, False), (0x800, True)):   # the upper case set first
        for code in range(128):
            ch = screen_char(code, lower, graphics)
            glyph = rom[setbase + code * 8:setbase + code * 8 + 8]
            for g in (glyph, bytes(b ^ 0xFF for b in glyph)):
                if g not in table or (table[g] == graphics and ch != graphics):
                    table[g] = ch
    table[bytes(8)] = " "
    table[bytes([0xFF] * 8)] = " "                  # a reversed space
    return [table.get(bytes(ram_set[c * 8:c * 8 + 8]), graphics) for c in range(256)]


def lines(scr, lower, chars=None, graphics="#", ecm=False):
    """25 lines of text from 1000 screen codes (chars: an own set's characters, else the ROM's)"""
    out = []
    for r in range(25):
        row = scr[r * 40:r * 40 + 40]
        if chars:
            text = "".join(chars[c & 0x3F if ecm else c] for c in row)
        else:
            text = "".join(screen_char(c & 0x3F if ecm else c, lower, graphics) for c in row)
        out.append(text.rstrip())
    while out and not out[-1]:
        out.pop()
    return out
