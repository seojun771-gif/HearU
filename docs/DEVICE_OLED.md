# 장치 OLED 표시 (ESP32 + INMP441 + SSD1306)

AI가 판단한 소리를 장치의 OLED 화면에 띄운다. 장치는 소리를 PC로 보내고, PC가 판단 결과를 돌려주면 OLED에 표시한다.

- 펌웨어: `device/esp32_hearu/esp32_hearu.ino`
- 통신 규격: [`shared/protocol.md`](../shared/protocol.md)
- PC 쪽: `ai/net_input.py`(판단 + 회신), `ai/device_test.py`(AI 없이 화면 시험)

> 이 펌웨어는 아직 실제 보드에서 컴파일·실행하지 않았다. PC 쪽(판단, 회신 패킷, 하트비트)은 가짜 장치로 시험했다.

## 1. 준비물과 배선

| 부품 | 핀 | ESP32 핀 (펌웨어 기본값) |
|---|---|---|
| INMP441 | VDD / GND | 3.3V / GND |
| | SCK | GPIO 32 |
| | WS | GPIO 25 |
| | SD | GPIO 33 |
| | L/R | GND (왼쪽 채널) |
| OLED 0.96" SSD1306 128x64 (I2C) | VCC / GND | 3.3V / GND |
| | SDA | GPIO 21 |
| | SCL | GPIO 22 |
| (보드에 있는 BOOT 버튼) | | GPIO 0: 알림 확인(끄기) |

핀이 다르면 펌웨어 맨 위 `설정` 부분의 숫자만 바꾼다. 1.3" OLED(SH1106 칩)면 `OLED_SH1106 1`.

## 2. 올리는 방법 (Arduino IDE)

1. 보드 매니저에서 **esp32 by Espressif Systems**(2.0.x 또는 3.x) 설치, 보드는 **ESP32 Dev Module**.
2. 라이브러리 매니저에서 **U8g2**(by oliver) 설치. 한글 글꼴(`u8g2_font_unifont_t_korean2`)이 들어 있다.
3. `esp32_hearu.ino`를 열고 `설정` 부분을 고친다.
   - `WIFI_SSID`, `WIFI_PASS`: PC와 같은 Wi-Fi (ESP32는 2.4GHz만 됨)
   - `PC_IP`: `net_input.py`를 실행하면 나오는 PC 주소
4. 업로드 → 시리얼 모니터(115200)에서 `Wi-Fi 연결됨. 장치 IP: …` 확인. OLED 첫 화면에도 IP가 나온다.

## 3. 실행

```powershell
cd hearu\ai
.venv\Scripts\python.exe net_input.py                                  # 판단 + OLED로 회신
.venv\Scripts\python.exe net_input.py --api http://localhost:8000      # 앱에도 같이 알림 (backend 실행 중일 때)
.venv\Scripts\python.exe net_input.py --model esp32_1122               # 다른 모델로 (기본: CNN models/cnn_esp32.pt)
```

처음 실행할 때 Windows 방화벽이 묻으면 **허용**해야 장치의 소리가 들어온다.

## 4. 화면

```
평소                              알림 (화재는 0.4초마다 반전 깜빡임)
┌────────────────────────────┐    ┌────────────────────────────┐
│WiFi OK  AI OK            #3│    │ALERT!  2s               +1 │
│────────────────────────────│    │                            │
│          듣는 중           │    │         화재경보기         │
│        172.30.1.77         │    │         FIRE ALARM         │
│[██████░░░░░░░░░░░░]  -38dB │    │ [████████████████░░]  96%  │
└────────────────────────────┘    └────────────────────────────┘
```

| 표시 | 뜻 |
|---|---|
| `WiFi OK / --` | Wi-Fi 연결 여부 |
| `AI OK / --` | PC(`net_input.py`)의 하트비트를 6초 안에 받았는지 |
| `#3` | 켜진 뒤 알림 수 |
| 소리 크기 막대 | 마이크 입력(-60~0 dB). 소리를 내도 안 움직이면 배선·채널 확인 |
| `ALERT!` / `CHECK?` | 신뢰도 80% 이상 / 미만(약한 알림, `net_input.py --weak`일 때만 옴) |
| `+1` | 덜 중요한 알림이 기다리는 중 (지금 알림이 끝나면 표시) |

유지 시간: 화재 15초, 나머지 6초. BOOT 버튼을 누르면 바로 끈다.

## 5. AI 없이 화면만 시험

```powershell
cd hearu\ai
.venv\Scripts\python.exe device_test.py --host <장치 IP> FIRE              # 화재 화면
.venv\Scripts\python.exe device_test.py --host <장치 IP> DOORBELL --conf 65 # 약한 알림
.venv\Scripts\python.exe device_test.py --host <장치 IP> --all             # 모든 소리 차례로
.venv\Scripts\python.exe device_test.py --host <장치 IP> --priority        # 우선순위 규칙
.venv\Scripts\python.exe serial_bridge.py --port COM3 --test 1             # USB 케이블로 (Wi-Fi 없이)
```

## 6. 점검 순서와 문제 해결

| 증상 | 확인할 것 |
|---|---|
| OLED가 안 켜짐 | SDA/SCL 바뀜, 전원 3.3V, 1.3"면 `OLED_SH1106 1` |
| 한글이 안 나오거나 깨짐 | U8g2 최신 버전 설치. 안 되면 `USE_KOREAN 0` (영어로 표시) |
| 화면이 뒤집힘 | `OLED_FLIP 1` |
| `WiFi --` 계속 | 이름·비밀번호, 5GHz 전용 Wi-Fi인지 |
| 소리 크기 막대가 0 | INMP441 배선, L/R→GND, `MIC_CHANNEL`을 `ONLY_RIGHT`로 바꿔 보기 |
| 소리가 깨짐(0dB 근처에 붙음) | `GAIN_SHIFT`를 15 또는 16으로 |
| `AI --` 계속 | `PC_IP`, `net_input.py` 실행 여부, Windows 방화벽 허용. PC 창에 `* 장치 연결됨`이 나오는지 |
| `AI OK`인데 알림이 안 옴 | PC 창의 `[수신 중]` 최대 음량이 0.005보다 큰지(`--gate`), 신뢰도 80% 미만인지(`--weak`로 시험) |

## 7. 남은 일
- 실제 보드에서 컴파일·배선 확인 (팀원과 함께)
- LED·진동 모터 연결 (같은 결과로 핀만 켜면 됨, 우선순위별 패턴 정하기)
- 앱 설정(소리별 끄기, 야간 모드)을 장치에 보내는 `CONFIG` 명령
- 장치 마이크 녹음 크기가 학습 데이터(ESP32 녹음 스케치)와 같은지 확인: 학습 전처리가 최대값으로 정규화하므로 크게 다르지 않지만, `GAIN_SHIFT`를 녹음 때와 맞추는 것이 안전
