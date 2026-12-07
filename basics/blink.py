import os
os.environ["LG_WD"] = "/tmp"          # lgpio's temp files go to /tmp (must come first)

import glob
import time
import lgpio

LED_PIN = 17      # GPIO 17 = physical pin 11
BUTTON_PIN = 27   # GPIO 27 = physical pin 13


def header_chip():
    """Find the gpiochip for the 40-pin header (labeled pinctrl-rp1 on the Pi 5)."""
    for path in glob.glob("/dev/gpiochip*"):
        n = int(path.removeprefix("/dev/gpiochip"))
        h = lgpio.gpiochip_open(n)
        label = lgpio.gpio_get_chip_info(h)[3]
        lgpio.gpiochip_close(h)
        if label == "pinctrl-rp1":
            return n
    raise RuntimeError("Couldn't find the header's gpiochip")


h = lgpio.gpiochip_open(header_chip())
lgpio.gpio_claim_output(h, LED_PIN)
lgpio.gpio_claim_input(h, BUTTON_PIN, lgpio.SET_PULL_UP)   # built-in pull-up resistor

print("Running. Hold the button to keep the LED on. Ctrl+C to stop.")
last_pressed = False

try:
    while True:
        pressed = lgpio.gpio_read(h, BUTTON_PIN) == 0   # pressed connects the pin to GND

        if pressed != last_pressed:                     # log only when it changes
            print("Button PRESSED" if pressed else "Button released")
            last_pressed = pressed

        if pressed:
            lgpio.gpio_write(h, LED_PIN, 1)
        else:
            lgpio.gpio_write(h, LED_PIN, int(time.time() * 2) % 2)   # half second on, half off

        time.sleep(0.02)                                # check 50 times a second
except KeyboardInterrupt:
    pass
finally:
    lgpio.gpio_write(h, LED_PIN, 0)                     # leave the LED off
    lgpio.gpiochip_close(h)
    print("Stopped.")