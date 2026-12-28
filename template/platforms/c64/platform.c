/* The C64's machine layer (cc65's text console): the rp_ calls of retro_platform.h. */
#include <conio.h>
#include <string.h>
#include "retro_platform.h"

/* The screen and the characters are in the VIC's last 16 KB, so that they leave the program its memory: the
 * screen at $CC00 (the Makefile keeps cc65's stack below), the characters in the RAM under the KERNAL. */
#define SCREEN  ((unsigned char *)0xCC00)
#define COLOURS ((unsigned char *)0xD800)
#define CHARS   ((unsigned char *)0xE800)       /* writes go to the RAM, reads would give the ROM */
#define VIC_MEM (*(unsigned char *)0xD018)
#define VIC_BANK (*(unsigned char *)0xDD00)     /* bits 0-1; the others are the serial bus */
#define HIBASE  (*(unsigned char *)0x0288)      /* the screen's page for the KERNAL */
#define LINES   ((unsigned char *)0xD9)         /* the KERNAL's high bytes of the 25 lines, + $80 */
#define CPU_PORT (*(unsigned char *)0x01)

static void copy_chars(void)            /* the upper/lower case set: at $D800 when bit 2 of $01 is 0 */
{
    __asm__("sei");                     /* no interrupts while the I/O chips are switched away */
    CPU_PORT &= ~4;
    memcpy(CHARS, (unsigned char *)0xD800, 2048);
    CPU_PORT |= 4;
    __asm__("cli");
}

void rp_shape(char code, const unsigned char *bits)
{
    unsigned char c = code;             /* PETSCII -> screen code */

    if (c >= 0x40)
        c = c >= 0xC0 ? c - 0x80 : c - 0x40;
    memcpy(CHARS + ((unsigned int)c << 3), bits, 8);
}

unsigned char rp_init(void)
{
    copy_chars();
    VIC_BANK &= 0xFC;                   /* $C000-$FFFF */
    VIC_MEM = 0x3A;                     /* the upper/lower case set: cc65's PETSCII literals show as written */
    HIBASE = 0xCC;                      /* clrscr makes the KERNAL use it */
    bgcolor(COLOR_BLACK);
    bordercolor(COLOR_BLACK);
    textcolor(COLOR_WHITE);
    clrscr();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-lib adds them */
}

void rp_exit(void)
{
    unsigned char i, x = wherex(), y = wherey();

    memcpy((unsigned char *)0x0400, SCREEN, 1000);      /* the text stays readable */
    HIBASE = 0x04;
    for (i = 0; i < 25; ++i)
        LINES[i] = 0x84 + (i * 40u >> 8);
    gotoxy(x, y);
    VIC_BANK |= 3;
    VIC_MEM = 0x17;                     /* the ROM's characters */
    bgcolor(COLOR_BLUE);                /* BASIC works in the upper/lower case set */
    bordercolor(COLOR_LIGHTBLUE);
    textcolor(COLOR_WHITE);
}

void rp_colour(unsigned char c)
{
    static const unsigned char colours[6] = {
        COLOR_WHITE, COLOR_LIGHTRED, COLOR_LIGHTGREEN, COLOR_YELLOW, COLOR_CYAN, COLOR_PURPLE };

    textcolor(colours[c]);
}

void rp_clear(void)
{
    clrscr();
}

/* cc65's console does not scroll: past the last line it wraps to the top. Scroll by hand. */
static void scroll_up(void)
{
    memmove(SCREEN, SCREEN + 40, 24 * 40);
    memmove(COLOURS, COLOURS + 40, 24 * 40);
    memset(SCREEN + 24 * 40, ' ', 40);
    memset(COLOURS + 24 * 40, *(unsigned char *)0x0286, 40);   /* the current text colour */
}

static void next_line(void)
{
    if (wherey() >= 24) {
        scroll_up();
        gotoxy(0, 24);
    } else
        gotoxy(0, wherey() + 1);
}

void rp_print(const char *s)
{
    for (; *s; ++s) {
        if (*s == '\n')
            next_line();
        else if (wherex() == 39 && wherey() >= 24) {
            cputc(*s);                  /* the last cell: print it, then scroll, not wrap */
            scroll_up();
            gotoxy(0, 24);
        } else
            cputc(*s);
    }
}

/* PETSCII from the keyboard -> the codes of retro_platform.h. Letters as cc65 writes them: 'A' is 193 */
static unsigned char key_code(unsigned char c)
{
    switch (c) {
    case 0x91: return RP_KEY_UP;
    case 0x11: return RP_KEY_DOWN;
    case 0x9D: return RP_KEY_LEFT;
    case 0x1D: return RP_KEY_RIGHT;
    case 0x14: return RP_KEY_DEL;
    case 0x0D: return RP_KEY_ENTER;
    case 0x03: return RP_KEY_ESC;       /* RUN/STOP */
    }
    if (c >= 0x41 && c <= 0x5A)         /* without Shift: upper case too */
        return c + 0x80;
    return c;
}

unsigned char rp_key(void)
{
    return kbhit() ? key_code(cgetc()) : RP_KEY_NONE;
}

unsigned char rp_wait_key(void)
{
    return key_code(cgetc());           /* the C64 joystick does not type keys */
}

void rp_text(unsigned char row, unsigned char col, const char *s, unsigned char width)
{
    unsigned char x = wherex(), y = wherey();

    if (row < RP_ROWS) {
        gotoxy(col, row);
        for (; width && col < RP_COLS; --width, ++col)
            cputc(*s ? *s++ : ' ');     /* after the last cell cc65's cursor wraps, nothing scrolls */
        gotoxy(x, y);
    }
}

/* the SID's voice 1 */
#define SID_REG(n)  (*(unsigned char *)(0xD400 + (n)))

void rp_tone(unsigned char note)
{
    static const unsigned int tones[12] = {     /* C6 to B6, PAL */
        17820, 18880, 20003, 21192, 22452, 23787, 25202, 26700, 28288, 29970, 31752, 33640U };
    static unsigned char playing;
    unsigned char down = 4;
    unsigned int f;

    if (note == playing)
        return;
    playing = note;
    if (!note) {
        SID_REG(4) = 0x40;                  /* gate off */
        return;
    }
    if (note == RP_NOISE)
        f = 0x1800;
    else {
        for (f = note - RP_TONE_LOW; f >= 12; f -= 12)
            --down;
        f = tones[f] >> down;
    }
    SID_REG(0) = f;
    SID_REG(1) = f >> 8;
    SID_REG(3) = 8;                         /* a square wave */
    SID_REG(5) = 0;                         /* at once at full volume, and at once silent */
    SID_REG(6) = 0xF0;
    SID_REG(24) = 10;
    SID_REG(4) = note == RP_NOISE ? 0x81 : 0x41;
}

/* the KERNAL's jiffy clock at $A0-$A2: the low two bytes */
unsigned int rp_clock(void)
{
    unsigned char hi, lo;

    do {                                /* the interrupt may count between the two reads */
        hi = *(volatile unsigned char *)0xA1;
        lo = *(volatile unsigned char *)0xA2;
    } while (hi != *(volatile unsigned char *)0xA1);
    return ((unsigned int)hi << 8) | lo;
}

/* joystick in port 2: CIA 1 port A, 0 = pressed (port 1 would read as keys) */
#define PORT2  (*(volatile unsigned char *)0xDC00)

unsigned char rp_stick(void)
{
    unsigned char j = ~PORT2;

    if (j & 1) return RP_KEY_UP;
    if (j & 2) return RP_KEY_DOWN;
    if (j & 4) return RP_KEY_LEFT;
    if (j & 8) return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_fire(void)
{
    return !(PORT2 & 0x10);
}
