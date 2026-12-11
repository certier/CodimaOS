CODIMA_UI_VERSION = 0.1.0
CODIMA_UI_SITE = $(BR2_EXTERNAL_CODIMA_PATH)/package/codima-ui/src
CODIMA_UI_SITE_METHOD = local
CODIMA_UI_LICENSE = GPL-3.0-or-later
CODIMA_UI_DEPENDENCIES =

define CODIMA_UI_BUILD_CMDS
	$(TARGET_MAKE_ENV) $(MAKE) -C $(@D) \
		CC="$(TARGET_CC)" CFLAGS="$(TARGET_CFLAGS) -Wall -Wextra -O2"
endef

define CODIMA_UI_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/codima-ui $(TARGET_DIR)/usr/bin/codima-ui
endef

$(eval $(generic-package))
