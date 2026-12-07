#!/usr/bin/env python3
"""MCP3008 조도 센서와 버튼으로 NeoPixel 8구를 제어합니다.

동작:
- 밝음: 초록색
- 어두움: 노랑부터 시작, 버튼을 누를 때마다 흰색 -> 보라색 -> 하늘색 순환
- 버튼 빠르게 두 번 누르기: NeoPixel 켜기/끄기
- 밝기 버튼: 밝기 1단 -> 2단 -> 3단 순환
- 조도 센서: MCP3008 CH0
- 색상/전원 버튼: BCM GPIO23 (물리 핀 16)
- 밝기 버튼: BCM GPIO24 (물리 핀 18)
- 버튼 입력은 내부 풀업 사용
"""

import time

import adafruit_dht
import board
import RPi.GPIO as GPIO
import spidev
from rpi_ws281x import Color, PixelStrip


# NeoPixel 8구 설정
LED_COUNT = 8
LED_PIN = 18          # BCM GPIO18, 물리 핀 12
LED_FREQ_HZ = 800_000
LED_DMA = 10
LED_BRIGHTNESS = 16   # 시작 밝기 1단
BRIGHTNESS_LEVELS = (16, 40, 64)  # 1단, 2단, 3단 (최대값 제한)
LED_INVERT = False
LED_CHANNEL = 0

# MCP3008 설정: SPI0, CE0
SPI_BUS = 0
SPI_DEVICE = 0
SPI_SPEED_HZ = 1_000_000
LIGHT_CHANNEL = 0     # LDR이 CH1에 연결되어 있으면 1로 변경

# DHT11 설정: BCM GPIO4, 물리 핀 7
TEMPERATURE_PIN = board.D4
TEMPERATURE_READ_INTERVAL_SEC = 2.0

# 조도 판정값 (기존 350/450에서 상향)
# LDR 회로가 3.3V -> LDR -> MCP3008 입력 노드 -> 10kΩ -> GND일 때
# 밝을수록 ADC 값이 커집니다.
DARK_THRESHOLD = 600
BRIGHT_THRESHOLD = 700
READ_SAMPLES = 5

# 버튼 설정
BUTTON_PIN = 23       # BCM GPIO23, 물리 핀 16
BRIGHTNESS_BUTTON_PIN = 24  # BCM GPIO24, 물리 핀 18
DEBOUNCE_SEC = 0.05
DOUBLE_CLICK_SEC = 0.45

COLOR_GREEN = Color(0, 255, 0)
COLOR_BLUE = Color(0, 0, 255)
COLOR_RED = Color(255, 0, 0)
DARK_COLORS = (
    ("노랑", Color(255, 160, 0)),
    ("흰색", Color(160, 160, 160)),
    ("보라", Color(128, 0, 255)),
    ("하늘색", Color(0, 160, 255)),
)
COLOR_OFF = Color(0, 0, 0)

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


def read_average(spi: spidev.SpiDev, channel: int, samples: int) -> int:
    """MCP3008 값을 여러 번 읽어 평균을 반환합니다."""
    readings = [read_mcp3008(spi, channel) for _ in range(samples)]
    return sum(readings) // len(readings)


def main() -> None:
    """조도, 온도, 버튼 입력으로 NeoPixel 색상을 제어합니다."""
    spi = spidev.SpiDev()
    spi.open(SPI_BUS, SPI_DEVICE)
    spi.max_speed_hz = SPI_SPEED_HZ
    spi.mode = 0

    GPIO.setmode(GPIO.BCM)
    GPIO.setup(BUTTON_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(BRIGHTNESS_BUTTON_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    dht_device = adafruit_dht.DHT11(TEMPERATURE_PIN, use_pulseio=False)
    strip.begin()
    strip.setBrightness(BRIGHTNESS_LEVELS[0])

    is_dark = None
    light_on = True
    color_index = 0
    brightness_index = 0
    temperature_c = None
    last_temperature_read = 0.0

    # 버튼 디바운싱과 더블 클릭 판정 상태
    raw_button_state = GPIO.input(BUTTON_PIN)
    stable_button_state = raw_button_state
    raw_state_changed_at = time.monotonic()
    pending_click_at = None

    raw_brightness_button_state = GPIO.input(BRIGHTNESS_BUTTON_PIN)
    stable_brightness_button_state = raw_brightness_button_state
    brightness_raw_state_changed_at = time.monotonic()

    last_report = 0.0

    def show_current_mode() -> None:
        """현재 조도 모드와 켜짐 상태에 맞는 색을 표시합니다."""
        if not light_on:
            fill(COLOR_OFF)
        elif is_dark:
            name, color = DARK_COLORS[color_index]
            fill(color)
            print(f"어두움: {name}")
        else:
            # 밝을 때는 DHT11 온도에 따라 색을 정합니다.
            if temperature_c is None:
                fill(COLOR_GREEN)
                print("밝음: 온도 측정 대기 중 (초록색 임시 표시)")
            elif temperature_c <= 19:
                fill(COLOR_BLUE)
                print(f"밝음: {temperature_c:.1f}°C, 파랑")
            elif temperature_c >= 25:
                fill(COLOR_RED)
                print(f"밝음: {temperature_c:.1f}°C, 빨강")
            else:
                fill(COLOR_GREEN)
                print(f"밝음: {temperature_c:.1f}°C, 초록")

    def handle_single_click() -> None:
        """어두운 모드에서만 다음 색으로 이동합니다."""
        nonlocal color_index
        if not is_dark:
            print("밝은 상태에서는 단일 버튼 입력으로 색을 바꾸지 않습니다.")
            return

        color_index = (color_index + 1) % len(DARK_COLORS)
        if light_on:
            name, color = DARK_COLORS[color_index]
            fill(color)
            print(f"어두움: {name}")
        else:
            print(f"조명 꺼짐: 다음에 켤 색은 {DARK_COLORS[color_index][0]}입니다.")

    def handle_double_click() -> None:
        """조명을 켜거나 끕니다."""
        nonlocal light_on
        light_on = not light_on
        if light_on:
            print("조명 켜짐")
            show_current_mode()
        else:
            fill(COLOR_OFF)
            print("조명 꺼짐")

    def handle_brightness_click() -> None:
        """밝기를 1단, 2단, 3단 순서로 바꿉니다."""
        nonlocal brightness_index
        brightness_index = (brightness_index + 1) % len(BRIGHTNESS_LEVELS)
        strip.setBrightness(BRIGHTNESS_LEVELS[brightness_index])
        print(
            f"밝기 단계: {brightness_index + 1}/3 "
            f"({BRIGHTNESS_LEVELS[brightness_index]}/255)"
        )
        if light_on:
            show_current_mode()

    print("조도 무드등을 시작합니다. 종료하려면 Ctrl+C를 누르세요.")
    print("어두울 때 한 번 누르면 색 변경, 빠르게 두 번 누르면 켜기/끄기입니다.")
    print("추가 밝기 버튼을 누르면 밝기가 1단 -> 2단 -> 3단 순서로 바뀝니다.")
    print("밝을 때는 온도 기준: 19°C 이하 파랑, 20~24°C 초록, 25°C 이상 빨강입니다.")
    print(f"현재 밝기 단계: 1/3 ({BRIGHTNESS_LEVELS[0]}/255)")
    print(f"어두움 기준 ADC < {DARK_THRESHOLD}, 밝음 복귀 기준 ADC >= {BRIGHT_THRESHOLD}")

    try:
        while True:
            now = time.monotonic()
            light_level = read_average(spi, LIGHT_CHANNEL, READ_SAMPLES)

            # DHT11은 2초 간격으로 읽습니다. 읽기 실패 시 마지막 정상값을 유지합니다.
            temperature_updated = False
            if now - last_temperature_read >= TEMPERATURE_READ_INTERVAL_SEC:
                last_temperature_read = now
                try:
                    new_temperature = dht_device.temperature
                    if new_temperature is not None:
                        temperature_c = float(new_temperature)
                        temperature_updated = True
                except RuntimeError as error:
                    print(f"DHT11 읽기 재시도: {error}")

            # 첫 측정으로 현재 밝기 상태를 정합니다. 어두우면 노랑부터 시작합니다.
            if is_dark is None:
                is_dark = light_level < DARK_THRESHOLD
                color_index = 0
                show_current_mode()

            elif is_dark and light_level >= BRIGHT_THRESHOLD:
                is_dark = False
                show_current_mode()

            elif not is_dark and light_level <= DARK_THRESHOLD:
                is_dark = True
                color_index = 0
                show_current_mode()

            elif temperature_updated and not is_dark and light_on:
                show_current_mode()

            # 버튼 상태 변화가 50ms 이상 유지된 경우에만 실제 입력으로 처리합니다.
            current_raw_state = GPIO.input(BUTTON_PIN)
            if current_raw_state != raw_button_state:
                raw_button_state = current_raw_state
                raw_state_changed_at = now

            if (
                raw_button_state != stable_button_state
                and now - raw_state_changed_at >= DEBOUNCE_SEC
            ):
                stable_button_state = raw_button_state

                # 풀업 입력은 버튼을 놓았을 때 HIGH가 됩니다. 놓는 순간 클릭으로 기록합니다.
                if stable_button_state == GPIO.HIGH:
                    if pending_click_at is not None and now - pending_click_at <= DOUBLE_CLICK_SEC:
                        pending_click_at = None
                        handle_double_click()
                    else:
                        pending_click_at = now

            # 두 번째 클릭이 정해진 시간 안에 오지 않으면 단일 클릭으로 확정합니다.
            if pending_click_at is not None and now - pending_click_at > DOUBLE_CLICK_SEC:
                pending_click_at = None
                handle_single_click()

            # 두 번째 버튼은 밝기 단계를 순환합니다.
            current_raw_brightness_state = GPIO.input(BRIGHTNESS_BUTTON_PIN)
            if current_raw_brightness_state != raw_brightness_button_state:
                raw_brightness_button_state = current_raw_brightness_state
                brightness_raw_state_changed_at = now

            if (
                raw_brightness_button_state != stable_brightness_button_state
                and now - brightness_raw_state_changed_at >= DEBOUNCE_SEC
            ):
                stable_brightness_button_state = raw_brightness_button_state
                if stable_brightness_button_state == GPIO.HIGH:
                    handle_brightness_click()

            if now - last_report >= 2:
                state_text = "어두움" if is_dark else "밝음"
                print(f"조도 ADC: {light_level}/1023 ({state_text})")
                last_report = now

            time.sleep(0.02)

    except KeyboardInterrupt:
        print("\n사용자가 중지했습니다.")

    finally:
        fill(COLOR_OFF)
        dht_device.exit()
        spi.close()
        GPIO.cleanup([BUTTON_PIN, BRIGHTNESS_BUTTON_PIN])
        print("NeoPixel을 끄고 SPI와 버튼 GPIO를 정리했습니다.")


if __name__ == "__main__":
    main()
