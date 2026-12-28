/* The C64's machine layer (cc65's text console): the rp_ calls of retro_platform.h. */
#include <conio.h>
#include <string.h>
#include "retro_platform.h"

#define SCREEN  ((unsigned char *)0x0400)
#define COLOURS ((unsigned char *)0xD800)

unsigned char rp_init(void)
{
    *(unsigned char *)0xD018 = 0x17;    /* VIC: the upper/lower case set, so that cc65's PETSCII */
    bgcolor(COLOR_BLUE);                /* literals show as written */
    bordercolor(COLOR_LIGHTBLUE);
    textcolor(COLOR_WHITE);
    clrscr();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-lib adds them */
}

void rp_exit(void)
{
    /* nothing to undo: BASIC works in the upper/lower case set */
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

/* PETSCII from the keyboard -> the codes of retro_platform.h */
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
    if (c >= 0xC1 && c <= 0xDA)         /* shifted letters: upper case like the others */
        return c - 0x80;
    return c;                           /* letters 0x41-0x5A, digits and signs: ASCII already */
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
