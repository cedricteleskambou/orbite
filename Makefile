XML := /usr/share/wayland-protocols/staging/ext-idle-notify/ext-idle-notify-v1.xml
.PHONY: all install test uninstall
all: build/orbite-idle
build/orbite-idle: orbite/idle.c
	mkdir -p build
	wayland-scanner client-header $(XML) build/idle.h
	wayland-scanner private-code $(XML) build/idle.c
	$(CC) -std=c11 -Wall -O2 -Ibuild $< build/idle.c -lwayland-client -o $@
test:
	python3 -m unittest discover -v -s tests
	find web extensions -type f -name "*.js" -print0 | xargs -0 -n1 node --check
install: all
	python3 scripts/install.py
uninstall:
	python3 scripts/install.py --remove
