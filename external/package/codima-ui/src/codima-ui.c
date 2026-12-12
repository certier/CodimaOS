/*
 * codima-ui - CodimaOS framebuffer shell for the Apple TV 2
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <errno.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <linux/kd.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/reboot.h>
#include <sys/select.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

#include "font8x8_basic.h"

#define VERSION "0.1.0"
#define MAX_INPUTS 16

static int fb_fd = -1;
static int tty_fd = -1;
static uint8_t *fb_mem;
static size_t fb_size;
static struct fb_var_screeninfo vinfo;
static struct fb_fix_screeninfo finfo;
static int fb_bpp;
static uint32_t *canvas;
static int W, H;

struct input_dev {
	int fd;
	char name[64];
};

static struct input_dev inputs[MAX_INPUTS];
static int ninputs;

enum screen {
	SCR_HOME,
	SCR_MEDIA,
	SCR_SETTINGS,
	SCR_ABOUT,
};

static enum screen screen = SCR_HOME;
static int selected;
static int confirm_restart;

static const char *home_items[] = {
	"Media",
	"Settings",
	"About",
	"Restart",
};

#define C_BG_TOP   0x0b1020
#define C_BG_BOT   0x05070d
#define C_PANEL    0x121a30
#define C_PANEL2   0x1a2340
#define C_TEXT     0xe8eefc
#define C_DIM      0x8a96b4
#define C_ACCENT   0x2ec4b6
#define C_ACCENT2  0xff8a3d
#define C_BAR      0x0a0f1c

static void update_size(void)
{
	W = (int)vinfo.xres;
	H = (int)vinfo.yres;
}

static void fill_rect(int x, int y, int w, int h, uint32_t color)
{
	int x0 = x < 0 ? 0 : x;
	int y0 = y < 0 ? 0 : y;
	int x1 = x + w > W ? W : x + w;
	int y1 = y + h > H ? H : y + h;

	for (int yy = y0; yy < y1; yy++) {
		uint32_t *row = canvas + (size_t)yy * W;
		for (int xx = x0; xx < x1; xx++)
			row[xx] = color;
	}
}

static void draw_char(int x, int y, int ch, int scale, uint32_t color)
{
	if (ch < 0 || ch > 127 || scale < 1)
		return;

	const unsigned char *glyph = (const unsigned char *)font8x8_basic[ch];
	for (int row = 0; row < 8; row++) {
		unsigned char bits = glyph[row];
		for (int col = 0; col < 8; col++) {
			if (!((bits >> col) & 1))
				continue;
			fill_rect(x + col * scale, y + row * scale,
				  scale, scale, color);
		}
	}
}

static int draw_text(int x, int y, int scale, uint32_t color, const char *text)
{
	int cx = x;

	while (*text) {
		draw_char(cx, y, (unsigned char)*text, scale, color);
		cx += 8 * scale + (scale > 1 ? scale : 1);
		text++;
	}
	return cx - x;
}

static int text_width(const char *text, int scale)
{
	return (int)strlen(text) * (8 * scale + (scale > 1 ? scale : 1));
}

static void draw_text_center(int y, int scale, uint32_t color, const char *text)
{
	int w = text_width(text, scale);
	draw_text((W - w) / 2, y, scale, color, text);
}

static void present(void)
{
	if (fb_bpp == 32) {
		for (int y = 0; y < H; y++)
			memcpy(fb_mem + (size_t)y * finfo.line_length,
			       canvas + (size_t)y * W, (size_t)W * 4);
	} else if (fb_bpp == 16) {
		for (int y = 0; y < H; y++) {
			uint16_t *dst = (uint16_t *)(fb_mem +
					(size_t)y * finfo.line_length);
			uint32_t *src = canvas + (size_t)y * W;
			for (int x = 0; x < W; x++) {
				uint32_t c = src[x];
				dst[x] = (uint16_t)(((c >> 8) & 0xf800) |
						    ((c >> 5) & 0x07e0) |
						    ((c >> 3) & 0x001f));
			}
		}
	}
}

static void draw_background(void)
{
	for (int y = 0; y < H; y++) {
		int t = (H > 1) ? (y * 255 / (H - 1)) : 0;
		int r = ((C_BG_TOP >> 16) & 0xff) * (255 - t) / 255 +
			((C_BG_BOT >> 16) & 0xff) * t / 255;
		int g = ((C_BG_TOP >> 8) & 0xff) * (255 - t) / 255 +
			((C_BG_BOT >> 8) & 0xff) * t / 255;
		int b = (C_BG_TOP & 0xff) * (255 - t) / 255 +
			(C_BG_BOT & 0xff) * t / 255;
		uint32_t color = (uint32_t)((r << 16) | (g << 8) | b);
		uint32_t *row = canvas + (size_t)y * W;
		for (int x = 0; x < W; x++)
			row[x] = color;
	}
}

static void draw_header(void)
{
	time_t now = time(NULL);
	struct tm tm;
	char clock[16];

	localtime_r(&now, &tm);
	strftime(clock, sizeof(clock), "%H:%M", &tm);

	fill_rect(0, 0, W, 56, C_BAR);
	fill_rect(0, 55, W, 2, C_ACCENT);
	draw_text(28, 16, 3, C_ACCENT, "CodimaOS");
	draw_text(28 + text_width("CodimaOS", 3) + 20, 24, 2, C_DIM,
		  "for Apple TV");

	int cw = text_width(clock, 3);
	draw_text(W - 28 - cw, 16, 3, C_TEXT, clock);
}

static void draw_footer(const char *hint)
{
	fill_rect(0, H - 44, W, 44, C_BAR);
	fill_rect(0, H - 46, W, 2, C_PANEL2);
	draw_text_center(H - 30, 2, C_DIM, hint);
}

static void draw_home(void)
{
	char hint[128];
	int panel_w = 620;
	int panel_x = (W - panel_w) / 2;
	int item_h = 66;
	int y0 = 250;

	draw_text_center(110, 6, C_TEXT, "Welcome");
	draw_text_center(176, 2, C_DIM,
			 "Linux on the Apple TV 2  -  A4  -  720p");

	fill_rect(panel_x, y0 - 24, panel_w, 24, C_BG_TOP);
	for (int i = 0; i < 4; i++) {
		int y = y0 + i * (item_h + 12);
		int active = (i == selected);

		fill_rect(panel_x, y, panel_w, item_h,
			  active ? C_PANEL2 : C_PANEL);
		if (active) {
			fill_rect(panel_x, y, 8, item_h, C_ACCENT);
			fill_rect(panel_x + panel_w - 8, y, 8, item_h,
				  C_ACCENT2);
		}
		draw_text(panel_x + 36, y + 20, 4,
			  active ? C_TEXT : C_DIM, home_items[i]);
		if (active)
			draw_text(panel_x + panel_w - 70, y + 24, 3,
				  C_ACCENT, ">");
	}

	snprintf(hint, sizeof(hint),
		 "Up/Down navigate    Play/Pause select    Menu back");
	draw_footer(hint);
}

static void draw_media(void)
{
	int x = 120;
	int y = 130;

	draw_text(x, y, 5, C_TEXT, "Media");
	fill_rect(x, y + 54, 90, 4, C_ACCENT);
	y += 100;

	draw_text(x, y, 2, C_DIM, "No media source is configured yet.");
	y += 36;
	draw_text(x, y, 2, C_DIM, "This build boots entirely from RAM (initramfs).");
	y += 36;
	draw_text(x, y, 2, C_DIM, "Storage, Wi-Fi and Ethernet drivers land in a later build.");
	y += 70;

	fill_rect(x, y, W - 2 * x, 150, C_PANEL);
	fill_rect(x, y, 6, 150, C_ACCENT2);
	draw_text(x + 30, y + 26, 3, C_TEXT, "Coming next");
	draw_text(x + 30, y + 76, 2, C_DIM,
		  "USB media  -  network shares  -  video playback");
	draw_text(x + 30, y + 112, 2, C_DIM,
		  "CodimaOS is bring-up software: no NAND writes, ever.");

	draw_footer("Menu  back");
}

static void draw_settings(void)
{
	struct utsname uts;
	int x = 120;
	int y = 130;
	int row = 0;

	draw_text(x, y, 5, C_TEXT, "Settings");
	fill_rect(x, y + 54, 120, 4, C_ACCENT);
	y += 100;

	uname(&uts);

	fill_rect(x, y, W - 2 * x, 340, C_PANEL);

	const char *keys[] = {
		"Display",
		"Framebuffer",
		"Kernel",
		"Remote inputs",
		"Storage",
		"CodimaOS",
	};
	char values[6][128];

	snprintf(values[0], sizeof(values[0]), "%dx%d, %d bpp", W, H, fb_bpp);
	snprintf(values[1], sizeof(values[1]), "%.12s", finfo.id);
	snprintf(values[2], sizeof(values[2]), "%s", uts.release);
	snprintf(values[3], sizeof(values[3]), "%d device(s)", ninputs);
	snprintf(values[4], sizeof(values[4]), "RAM only (NAND untouched)");
	snprintf(values[5], sizeof(values[5]), "%s", VERSION);

	for (int i = 0; i < 6; i++) {
		draw_text(x + 36, y + 30 + row * 50, 3, C_DIM, keys[i]);
		draw_text(x + 300, y + 30 + row * 50, 3, C_TEXT, values[i]);
		row++;
	}

	draw_footer("Menu  back");
}

static void draw_about(void)
{
	int x = 120;
	int y = 120;

	draw_text(x, y, 6, C_ACCENT, "CodimaOS");
	draw_text(x + text_width("CodimaOS", 6) + 24, y + 20, 3, C_DIM,
		  VERSION);
	y += 90;

	draw_text(x, y, 3, C_TEXT, "A small Linux OS for the Apple TV 2.");
	y += 44;
	draw_text(x, y, 2, C_DIM, "AppleTV2,1 / k66ap / Apple A4 / 256 MB RAM / 720p");
	y += 30;
	draw_text(x, y, 2, C_DIM, "Linux kernel: apple-n90 A4 tree + Codima k66 device tree");
	y += 30;
	draw_text(x, y, 2, C_DIM, "Userland: Buildroot, musl and BusyBox");
	y += 30;
	draw_text(x, y, 2, C_DIM, "Boot: openiBoot aTV2G, loaded over USB with SHAtter");
	y += 60;

	fill_rect(x, y, W - 2 * x, 120, C_PANEL);
	fill_rect(x, y, 6, 120, C_ACCENT);
	draw_text(x + 30, y + 24, 3, C_TEXT, "Free software");
	draw_text(x + 30, y + 72, 2, C_DIM,
		  "GPL-3.0-or-later. Kernel GPL-2.0. openiBoot GPL-3.0.");

	draw_footer("Menu  back");
}

static void draw_confirm(void)
{
	int w = 620;
	int h = 220;
	int x = (W - w) / 2;
	int y = (H - h) / 2;

	fill_rect(0, 0, W, H, 0x000000);
	fill_rect(x, y, w, h, C_PANEL2);
	fill_rect(x, y, w, 6, C_ACCENT2);

	draw_text_center(y + 40, 4, C_TEXT, "Restart Apple TV?");
	draw_text_center(y + 110, 2, C_DIM,
			 "Play/Pause to restart, Menu to cancel.");
	draw_text_center(y + 150, 2, C_DIM,
			 "CodimaOS is tethered: you will need the USB boot again.");
}

static void draw(void)
{
	draw_background();
	draw_header();

	switch (screen) {
	case SCR_HOME:
		draw_home();
		break;
	case SCR_MEDIA:
		draw_media();
		break;
	case SCR_SETTINGS:
		draw_settings();
		break;
	case SCR_ABOUT:
		draw_about();
		break;
	}

	if (confirm_restart)
		draw_confirm();

	present();
}

static void move_selection(int delta)
{
	selected = (selected + delta + 4) % 4;
}

static void do_restart(void)
{
	sync();
	reboot(RB_AUTOBOOT);
}

static void activate(void)
{
	if (confirm_restart) {
		do_restart();
		return;
	}

	if (screen != SCR_HOME)
		return;

	switch (selected) {
	case 0:
		screen = SCR_MEDIA;
		break;
	case 1:
		screen = SCR_SETTINGS;
		break;
	case 2:
		screen = SCR_ABOUT;
		break;
	case 3:
		confirm_restart = 1;
		break;
	}
}

static void go_back(void)
{
	if (confirm_restart) {
		confirm_restart = 0;
		return;
	}
	screen = SCR_HOME;
}

static void handle_key(unsigned int code, int value)
{
	if (value == 0)
		return;

	if (code == KEY_POWER) {
		confirm_restart = 1;
		return;
	}

	if (confirm_restart) {
		switch (code) {
		case KEY_ENTER:
		case KEY_PLAYPAUSE:
		case KEY_SELECT:
		case KEY_OK:
			do_restart();
			break;
		case KEY_MENU:
		case KEY_BACK:
		case KEY_ESC:
			confirm_restart = 0;
			break;
		}
		return;
	}

	switch (code) {
	case KEY_UP:
	case KEY_VOLUMEUP:
		if (screen == SCR_HOME)
			move_selection(-1);
		break;
	case KEY_DOWN:
	case KEY_VOLUMEDOWN:
		if (screen == SCR_HOME)
			move_selection(1);
		break;
	case KEY_LEFT:
		go_back();
		break;
	case KEY_RIGHT:
		activate();
		break;
	case KEY_ENTER:
	case KEY_PLAYPAUSE:
	case KEY_SELECT:
	case KEY_OK:
		activate();
		break;
	case KEY_MENU:
	case KEY_BACK:
	case KEY_ESC:
		go_back();
		break;
	}
}

static void close_inputs(void)
{
	for (int i = 0; i < ninputs; i++) {
		if (inputs[i].fd >= 0)
			close(inputs[i].fd);
		inputs[i].fd = -1;
	}
	ninputs = 0;
}

static int open_inputs(void)
{
	char path[64];
	char name[64];

	close_inputs();
	for (int i = 0; i < 32 && ninputs < MAX_INPUTS; i++) {
		snprintf(path, sizeof(path), "/dev/input/event%d", i);
		int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
		if (fd < 0)
			continue;

		/* select(2) cannot safely represent descriptors beyond FD_SETSIZE. */
		if (fd >= FD_SETSIZE) {
			close(fd);
			continue;
		}

		name[0] = '\0';
		if (ioctl(fd, EVIOCGNAME(sizeof(name) - 1), name) < 0)
			snprintf(name, sizeof(name), "event%d", i);

		inputs[ninputs].fd = fd;
		snprintf(inputs[ninputs].name, sizeof(inputs[ninputs].name),
			 "%s", name);
		ninputs++;
	}
	return ninputs;
}

/* Return -1 if an input disappeared or became unusable so it can be rescanned. */
static int handle_input(int fd)
{
	struct input_event ev;

	for (;;) {
		ssize_t n = read(fd, &ev, sizeof(ev));
		if (n == (ssize_t)sizeof(ev)) {
			if (ev.type == EV_KEY)
				handle_key(ev.code, ev.value);
			continue;
		}
		if (n < 0 && errno == EINTR)
			continue;
		if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))
			return 0;
		return -1;
	}
}

static int open_framebuffer(void)
{
	size_t bytes_per_pixel;
	size_t min_line_length;
	size_t visible_size;
	size_t canvas_pixels;

	fb_fd = open("/dev/fb0", O_RDWR | O_CLOEXEC);
	if (fb_fd < 0)
		return -1;

	if (ioctl(fb_fd, FBIOGET_VSCREENINFO, &vinfo) < 0)
		return -1;
	if (ioctl(fb_fd, FBIOGET_FSCREENINFO, &finfo) < 0)
		return -1;

	update_size();
	fb_bpp = (int)vinfo.bits_per_pixel;

	/* This renderer implements only the two pixel layouts it can encode. */
	if (W <= 0 || H <= 0 ||
	    (fb_bpp != 16 && fb_bpp != 32) ||
	    vinfo.xres_virtual < vinfo.xres ||
	    vinfo.yres_virtual < vinfo.yres) {
		errno = EINVAL;
		return -1;
	}

	bytes_per_pixel = (size_t)fb_bpp / 8;
	if ((size_t)W > SIZE_MAX / bytes_per_pixel) {
		errno = EOVERFLOW;
		return -1;
	}
	min_line_length = (size_t)W * bytes_per_pixel;
	if ((size_t)finfo.line_length < min_line_length ||
	    finfo.smem_len == 0 ||
	    (size_t)H > SIZE_MAX / (size_t)finfo.line_length) {
		errno = EINVAL;
		return -1;
	}

	visible_size = (size_t)finfo.line_length * (size_t)H;
	fb_size = (size_t)finfo.smem_len;
	if (fb_size < visible_size) {
		errno = EINVAL;
		return -1;
	}

	/* Refuse unsupported channel layouts instead of silently drawing wrong colors. */
	if (fb_bpp == 32) {
		if (vinfo.red.offset != 16 || vinfo.red.length != 8 ||
		    vinfo.green.offset != 8 || vinfo.green.length != 8 ||
		    vinfo.blue.offset != 0 || vinfo.blue.length != 8) {
			errno = EINVAL;
			return -1;
		}
	} else if (vinfo.red.offset != 11 || vinfo.red.length != 5 ||
		   vinfo.green.offset != 5 || vinfo.green.length != 6 ||
		   vinfo.blue.offset != 0 || vinfo.blue.length != 5) {
		errno = EINVAL;
		return -1;
	}

	fb_mem = mmap(NULL, fb_size, PROT_READ | PROT_WRITE, MAP_SHARED,
		      fb_fd, 0);
	if (fb_mem == MAP_FAILED) {
		fb_mem = NULL;
		return -1;
	}

	if ((size_t)H > SIZE_MAX / (size_t)W) {
		errno = EOVERFLOW;
		return -1;
	}
	canvas_pixels = (size_t)W * (size_t)H;
	if (canvas_pixels > SIZE_MAX / sizeof(*canvas)) {
		errno = EOVERFLOW;
		return -1;
	}
	canvas = calloc(canvas_pixels, sizeof(*canvas));
	if (!canvas)
		return -1;

	return 0;
}

static void restore_terminal(void)
{
	if (tty_fd >= 0)
		ioctl(tty_fd, KDSETMODE, KD_TEXT);
}

static void on_signal(int sig)
{
	(void)sig;
	restore_terminal();
	_exit(0);
}

int main(void)
{
	if (open_framebuffer() < 0) {
		fprintf(stderr, "codima-ui: no usable framebuffer: %s\n",
			strerror(errno));
		return 1;
	}

	tty_fd = open("/dev/tty1", O_RDWR | O_CLOEXEC);
	if (tty_fd >= 0) {
		ioctl(tty_fd, KDSETMODE, KD_GRAPHICS);
		(void)!write(tty_fd, "\033[?25l", 6);
	}

	signal(SIGINT, on_signal);
	signal(SIGTERM, on_signal);
	signal(SIGHUP, on_signal);

	open_inputs();
	draw();

	for (;;) {
		fd_set rfds;
		struct timeval tv;
		int maxfd = -1;
		int ret;
		int rescan_inputs = 0;

		FD_ZERO(&rfds);
		for (int i = 0; i < ninputs; i++) {
			if (inputs[i].fd < 0 || inputs[i].fd >= FD_SETSIZE) {
				rescan_inputs = 1;
				break;
			}
			FD_SET(inputs[i].fd, &rfds);
			if (inputs[i].fd > maxfd)
				maxfd = inputs[i].fd;
		}

		tv.tv_sec = 1;
		tv.tv_usec = 0;

		ret = select(maxfd + 1, &rfds, NULL, NULL, &tv);
		if (ret > 0) {
			for (int i = 0; i < ninputs; i++) {
				if (FD_ISSET(inputs[i].fd, &rfds) &&
				    handle_input(inputs[i].fd) < 0) {
					rescan_inputs = 1;
					break;
				}
			}
		} else if (ret < 0 && errno == EINTR) {
			continue;
		} else if (ret < 0) {
			/* A detached evdev fd makes select fail with EBADF. */
			rescan_inputs = 1;
		}

		if (rescan_inputs || ninputs == 0)
			open_inputs();

		draw();
	}

	return 0;
}
