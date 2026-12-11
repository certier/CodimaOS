VERSION ?= $(shell cat VERSION)
PYTHON ?= python3
BUILDROOT_TAG ?= 2024.02
BUILD_DIR ?= $(CURDIR)/build
BR_DIR := $(BUILD_DIR)/buildroot
OUT_DIR := $(BUILD_DIR)/output
DL_DIR := $(BUILD_DIR)/dl

.PHONY: all build configure bundle fetch-openiboot installer-check clean distclean

all: build bundle

$(BR_DIR)/Makefile:
	mkdir -p $(BUILD_DIR)
	git clone --depth 1 --branch $(BUILDROOT_TAG) \
		https://github.com/buildroot/buildroot.git $(BR_DIR)

configure: $(BR_DIR)/Makefile
	$(MAKE) -C $(BR_DIR) O=$(OUT_DIR) BR2_EXTERNAL=$(CURDIR)/external \
		BR2_DL_DIR=$(DL_DIR) codima_atv2_defconfig

build: configure
	$(MAKE) -C $(BR_DIR) O=$(OUT_DIR) BR2_EXTERNAL=$(CURDIR)/external \
		BR2_DL_DIR=$(DL_DIR)

bundle:
	./scripts/mk-bundle.sh $(OUT_DIR)/images

fetch-openiboot:
	./scripts/fetch-openiboot.sh

installer-check:
	$(PYTHON) -m compileall -q installer/codima_install
	PYTHONPATH=installer $(PYTHON) -m codima_install.cli --version

clean:
	rm -rf build dist

distclean: clean
