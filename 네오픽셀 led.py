#!/usr/bin/env python3
"""Pi 4/400에서 NeoPixel 8구의 기본 RGB 점등을 시험합니다."""

import time

from rpi_ws281x import Color, PixelStrip

LED_COUNT = 8
LED_PIN = 18          # BCM GPIO18, 물리 핀 12 (PWM0)
LED_FREQ_HZ = 800_000
LED_DMA = 10
LED_BRIGHTNESS = 20   # 0..255: 낮은 밝기로 시험
LED_INVERT = False
LED_CHANNEL = 0

strip = PixelStrip(
    LED_COUNT,
    LED_PIN,
    LED_FREQ_HZ,
    LED_DMA,
    LED_INVERT,
    LED_BRIGHTNESS,
    LED_CHANNEL,
)


def fill(color: int) -> None:
    """모든 픽셀을 같은 색으로 채우고 출력합니다."""
    for pixel in range(LED_COUNT):
        strip.setPixelColor(pixel, color)
    strip.show()


def main() -> None:
    """RGB 전체 점등과 픽셀별 점등을 순서대로 시험합니다."""
    strip.begin()

    try:
        colors = (
            ("빨강", Color(255, 0, 0)),
            ("초록", Color(0, 255, 0)),
            ("파랑", Color(0, 0, 255)),
        )

        for name, color in colors:
            print(f"{name} 점등")
            fill(color)
            time.sleep(1)

        print("픽셀별 점등")
        fill(Color(0, 0, 0))
        for pixel in range(LED_COUNT):
            strip.setPixelColor(pixel, Color(0, 0, 255))
            strip.show()
            time.sleep(0.15)
            strip.setPixelColor(pixel, Color(0, 0, 0))
            strip.show()

    except KeyboardInterrupt:
        print("\n사용자가 중지했습니다.")

    finally:
        fill(Color(0, 0, 0))
        print("NeoPixel을 껐습니다.")


if __name__ == "__main__":
    main()

