"""Constants for Hue Gradient Presets."""

from datetime import timedelta

DOMAIN = "hue_gradient_presets"

CONF_DEVICE = "device"
CONF_COLOR_CORRECTION = "color_correction"
CORRECTION_AUTO = "auto"
CORRECTION_ON = "on"
CORRECTION_OFF = "off"
CORRECTION_MODES = [CORRECTION_AUTO, CORRECTION_ON, CORRECTION_OFF]

SUBENTRY_PRESET = "preset"
CONF_NAME = "name"
CONF_COLORS = "colors"
CONF_STYLE = "style"
CONF_ANIMATION = "animation"
CONF_BRIGHTNESS = "brightness"

OFF_OPTION = "Off"
ATTR_LAST_PRESET = "last_preset"

SERVICE_APPLY_PRESET = "apply_preset"
ATTR_PRESET = "preset"
ATTR_BRIGHTNESS = "brightness"
ATTR_ANIMATION = "animation"

# The gradient command resets brightness to full, so brightness goes in a
# second publish once the gradient has landed.
BRIGHTNESS_DELAY = 1.0
ANIMATION_INTERVAL = timedelta(seconds=4)
# How long to wait for each of Zigbee2MQTT's retained bridge messages before falling back.
TOPIC_TIMEOUT = 5.0
