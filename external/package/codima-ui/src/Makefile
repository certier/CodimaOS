CC ?= cc
CFLAGS ?= -Wall -Wextra -O2

codima-ui: codima-ui.c font8x8_basic.h
	$(CC) $(CFLAGS) -o $@ codima-ui.c

clean:
	rm -f codima-ui

.PHONY: clean
