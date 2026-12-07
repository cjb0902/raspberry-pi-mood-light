#!/usr/bin/env python3
"""MCP3008 조도 센서 값으로 NeoPixel 8구 색상을 제어합니다.

동작:
- 밝음: 초록색 유지
- 어두움: 빨강 -> 초록 -> 파랑 -> 보라를 각 10초씩 반복
- 조도 센서: MCP3008 CH0 (채널 0)
"""

import time

import spidev
from rpi_ws281x import Color, PixelStrip


# NeoPixel 8구 설정
LED_COUNT = 8
LED_PIN = 18          # BCM GPIO18, 물리 핀 12
LED_FREQ_HZ = 800_000
LED_DMA = 10
LED_BRIGHTNESS = 20   # 0..255, 레벨 변환기 없이 시험하므로 낮은 밝기
LED_INVERT = False
LED_CHANNEL = 0

# MCP3008 설정: SPI0, CE0
SPI_BUS = 0
SPI_DEVICE = 0
SPI_SPEED_HZ = 1_000_000
LIGHT_CHANNEL = 0     # LDR이 CH1에 연결되어 있으면 1로 변경

# LDR 회로가 3.3V -> LDR -> CH0 노드 -> 10kΩ -> GND일 때:
# 밝을수록 ADC 값이 커집니다.
DARK_THRESHOLD = 350
BRIGHT_THRESHOLD = 450
READ_SAMPLES = 5

COLOR_GREEN = Color(0, 255, 0)
DARK_COLORS = (
    ("빨강", Color(255, 0, 0)),
    ("초록", Color(0, 255, 0)),
    ("파랑", Color(0, 0, 255)),
    ("보라", Color(128, 0, 255)),
)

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
    """NeoPixel 전체를 한 색으로 설정합니다."""
    for pixel in range(LED_COUNT):
        strip.setPixelColor(pixel, color)
    strip.show()


def read_mcp3008(spi: spidev.SpiDev, channel: int) -> int:
    """MCP3008의 지정 채널에서 10-bit 값을 읽습니다."""
    if not 0 <= channel <= 7:
        raise ValueError("MCP3008 channel must be between 0 and 7")

    response = spi.xfer2([1, (8 + channel) << 4, 0])
    return ((response[1] & 0b11) << 8) | response[2]


def read_light_level(spi: spidev.SpiDev) -> int:
    """여러 번 읽어 평균을 내어 조도 값을 안정화합니다."""
    readings = [read_mcp3008(spi, LIGHT_CHANNEL) for _ in range(READ_SAMPLES)]
    return sum(readings) // len(readings)


def main() -> None:
    """밝기 상태에 따라 NeoPixel 색상을 갱신합니다."""
    spi = spidev.SpiDev()
    spi.open(SPI_BUS, SPI_DEVICE)
    spi.max_speed_hz = SPI_SPEED_HZ
    spi.mode = 0

    strip.begin()

    is_dark = None
    color_index = 0
    next_color_change = 0.0
    last_report = 0.0

    print("조도 무드등을 시작합니다. 종료하려면 Ctrl+C를 누르세요.")

    try:
        while True:
            light_level = read_light_level(spi)
            now = time.monotonic()

            # 초기 상태는 DARK_THRESHOLD를 기준으로 결정합니다.
            if is_dark is None:
                is_dark = light_level < DARK_THRESHOLD
                if is_dark:
                    color_index = 0
                    fill(DARK_COLORS[color_index][1])
                    next_color_change = now + 10
                    print("어두움: 빨강")
                else:
                    fill(COLOR_GREEN)
                    print("밝음: 초록")

            elif is_dark:
                # 어두운 상태에서 충분히 밝아지면 초록색으로 전환합니다.
                if light_level >= BRIGHT_THRESHOLD:
                    is_dark = False
                    fill(COLOR_GREEN)
                    print("밝음: 초록")
                elif now >= next_color_change:
                    color_index = (color_index + 1) % len(DARK_COLORS)
                    name, color = DARK_COLORS[color_index]
                    fill(color)
                    next_color_change = now + 10
                    print(f"어두움: {name}")

            else:
                # 밝은 상태에서 충분히 어두워지면 빨강부터 순환을 시작합니다.
                if light_level <= DARK_THRESHOLD:
                    is_dark = True
                    color_index = 0
                    name, color = DARK_COLORS[color_index]
                    fill(color)
                    next_color_change = now + 10
                    print(f"어두움: {name}")

            # 임계값 조정에 쓸 수 있도록 2초마다 ADC 값을 표시합니다.
            if now - last_report >= 2:
                print(f"조도 ADC: {light_level}/1023")
                last_report = now

            time.sleep(0.2)

    except KeyboardInterrupt:
        print("\n사용자가 중지했습니다.")

    finally:
        fill(Color(0, 0, 0))
        spi.close()
        print("NeoPixel을 끄고 SPI를 닫았습니다.")


if __name__ == "__main__":
    main()

