/*
  HearU 장치 펌웨어 (ESP32 + INMP441 마이크 + SSD1306 OLED 128x64)

  하는 일
    1) INMP441에서 16kHz 소리를 읽어 20ms(320샘플)마다 UDP로 PC(ai/net_input.py)에 보낸다.
    2) PC가 돌려준 판단 결과(5바이트)를 받아 OLED에 크게 띄운다.
       - 화재는 화면 깜빡임 + 15초 유지, 나머지는 6초 유지
       - 우선순위가 높은 소리(화재 > 아기 울음 > 초인종 > 문 두드림 > 사람 호출)가 낮은 소리를 덮는다.
         낮은 소리는 지금 알림이 끝난 뒤 표시한다.
       - BOOT 버튼(GPIO0)을 누르면 알림을 바로 끈다(확인).
    3) 평소에는 '듣는 중' + 소리 크기 막대 + Wi-Fi/PC 연결 상태를 보여 준다.
    4) USB 시리얼로 같은 5바이트 패킷을 받아도 똑같이 표시한다(serial_bridge.py --port COMx --test 1).

  패킷 규격: shared/protocol.md
    ESP32 -> PC (UDP 5005): [seq 2바이트 빅엔디언] + [int16 리틀엔디언 PCM 320개]
    PC -> ESP32 (UDP 5006): [0xAA, class_id, 신뢰도 0~100, 우선순위 1~6, 앞 4바이트 XOR]
                             class_id 0xFE = PC 하트비트(2초마다)

  필요한 것 (Arduino IDE)
    - 보드: "esp32 by Espressif Systems" 2.0.x 또는 3.x, 보드 선택 "ESP32 Dev Module"
    - 라이브러리: "U8g2 by oliver" (라이브러리 매니저에서 설치)
  설정은 아래 '설정' 부분만 고치면 된다. 자세한 설명: docs/DEVICE_OLED.md
*/
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Wire.h>
#include <U8g2lib.h>
#include <driver/i2s.h>

// ===================== 설정 =====================
const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* PC_IP     = "172.30.1.58";   // net_input.py를 실행하는 PC의 IP (net_input.py 첫 화면에 나옴)
const uint16_t PC_PORT    = 5005;        // net_input.py --port
const uint16_t LOCAL_PORT = 5006;        // 결과를 받는 장치 포트 (device_test.py --port)

// INMP441 (VDD 3.3V, GND, L/R -> GND)
#define I2S_SCK_PIN 32                    // INMP441 SCK
#define I2S_WS_PIN  25                    // INMP441 WS
#define I2S_SD_PIN  33                    // INMP441 SD
#define MIC_CHANNEL I2S_CHANNEL_FMT_ONLY_LEFT   // 소리 크기 막대가 계속 0이면 I2S_CHANNEL_FMT_ONLY_RIGHT로 바꿔 본다
#define GAIN_SHIFT  14                    // 32비트 -> 16비트 변환. 16 = 원래 크기, 14 = 4배(+12dB). 소리가 깨지면 15·16

// OLED (VCC 3.3V, GND, SDA, SCL)
#define OLED_SDA_PIN 21
#define OLED_SCL_PIN 22
#define OLED_SH1106  0                    // 1.3인치 OLED(SH1106 칩)면 1, 0.96인치(SSD1306)면 0
#define OLED_FLIP    0                    // 화면이 뒤집혀 보이면 1
#define USE_KOREAN   1                    // 한글 글꼴이 안 나오면 0 (영어로만 표시)

#define BUTTON_PIN   0                    // BOOT 버튼: 알림 확인(끄기)
// ===============================================

const int SAMPLE_RATE = 16000;
const int CHUNK = 320;                    // 20ms
const uint32_t HOLD_MS_FIRE = 15000;
const uint32_t HOLD_MS = 6000;
const uint32_t PC_TIMEOUT_MS = 6000;      // 하트비트가 이 시간 없으면 'PC 끊김'
const uint32_t DRAW_EVERY_MS = 100;       // 화면 갱신 간격 (I2C 전송이 오디오를 막지 않도록)

#if OLED_SH1106
U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE, OLED_SCL_PIN, OLED_SDA_PIN);
#else
U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE, OLED_SCL_PIN, OLED_SDA_PIN);
#endif

// shared/labels.json 과 같은 번호
const char* NAME_KO[] = {"기타", "화재경보기", "아기 울음", "초인종", "문 두드림", "사람 호출"};
const char* NAME_EN[] = {"OTHER", "FIRE ALARM", "BABY CRY", "DOORBELL", "KNOCK", "CALLING"};
const uint8_t PRIORITY[] = {6, 1, 2, 3, 4, 5};
const uint8_t HEARTBEAT_ID = 0xFE;

struct Alert {
  bool active = false;
  uint8_t cls = 0, conf = 0, prio = 6;
  uint32_t start = 0, hold = 0;
};

WiFiUDP udp;
Alert current, waiting;                   // waiting: 지금 알림보다 낮은 우선순위라 기다리는 알림(1개, 가장 높은 것)
uint32_t lastPcSeen = 0, lastDraw = 0, lastWifiTry = 0;
uint32_t alertCount = 0, packetsSent = 0;
float levelDb = -90;                      // 최근 20ms 소리 크기 (dBFS)
uint16_t seq = 0;
int32_t raw[CHUNK];
uint8_t pkt[2 + CHUNK * 2];

// ---------- 마이크 ----------
void setupMic() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = SAMPLE_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  cfg.channel_format = MIC_CHANNEL;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  cfg.dma_buf_count = 8;                  // 8 x 20ms = 160ms 여유 (화면 그리는 동안 소리 유실 방지)
  cfg.dma_buf_len = CHUNK;
  cfg.use_apll = false;

  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = I2S_SCK_PIN;
  pins.ws_io_num = I2S_WS_PIN;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = I2S_SD_PIN;

  i2s_driver_install(I2S_NUM_0, &cfg, 0, NULL);
  i2s_set_pin(I2S_NUM_0, &pins);
  i2s_zero_dma_buffer(I2S_NUM_0);
}

// 20ms를 읽어 PC로 보낸다. 소리 크기도 계산한다.
void readAndSend() {
  size_t got = 0;
  i2s_read(I2S_NUM_0, raw, sizeof(raw), &got, portMAX_DELAY);
  int n = got / 4;
  pkt[0] = seq >> 8;
  pkt[1] = seq & 0xFF;
  double sum = 0;
  for (int i = 0; i < n; i++) {
    int32_t s = raw[i] >> GAIN_SHIFT;
    if (s > 32767) s = 32767;
    if (s < -32768) s = -32768;
    pkt[2 + i * 2] = s & 0xFF;            // 리틀엔디언
    pkt[3 + i * 2] = (s >> 8) & 0xFF;
    sum += (double)s * s;
  }
  float rms = n ? sqrt(sum / n) / 32768.0 : 0;
  levelDb = rms > 1e-5 ? 20 * log10(rms) : -100;

  if (WiFi.status() == WL_CONNECTED && n > 0) {
    udp.beginPacket(PC_IP, PC_PORT);
    udp.write(pkt, 2 + n * 2);
    udp.endPacket();
    packetsSent++;
  }
  seq++;                                  // 0~65535 순환 (uint16_t)
}

// ---------- 결과 처리 ----------
void showAlert(uint8_t cls, uint8_t conf) {
  Alert a;
  a.active = true;
  a.cls = cls;
  a.conf = conf;
  a.prio = PRIORITY[cls];
  a.start = millis();
  a.hold = (cls == 1) ? HOLD_MS_FIRE : HOLD_MS;
  alertCount++;

  if (!current.active || a.prio <= current.prio) {   // 같거나 더 중요한 소리 -> 바로 표시 (덮인 알림은 버림)
    current = a;
  } else if (!waiting.active || a.prio < waiting.prio) {
    waiting = a;                          // 덜 중요한 소리 -> 지금 알림이 끝나면 표시
  }
  Serial.printf("결과: %s %u%% (우선순위 %u)\n", NAME_EN[cls], conf, a.prio);
}

// 5바이트 패킷 하나 처리. 형식이 틀리면 false.
bool handlePacket(const uint8_t* p) {
  if (p[0] != 0xAA || (uint8_t)(p[0] ^ p[1] ^ p[2] ^ p[3]) != p[4]) return false;
  lastPcSeen = millis();
  if (p[1] == HEARTBEAT_ID) return true;
  if (p[1] == 0 || p[1] > 5) return true; // UNKNOWN(기타)·알 수 없는 번호는 표시하지 않음
  showAlert(p[1], p[2] > 100 ? 100 : p[2]);
  return true;
}

void pollUdp() {
  int len;
  while ((len = udp.parsePacket()) > 0) {
    uint8_t b[16];
    int n = udp.read(b, sizeof(b));
    if (n == 5) handlePacket(b);
  }
}

// USB 시리얼: 바이트가 흩어져 와도 0xAA부터 5바이트씩 맞춘다.
void pollSerial() {
  static uint8_t b[5];
  static int idx = 0;
  while (Serial.available()) {
    uint8_t c = Serial.read();
    if (idx == 0 && c != 0xAA) continue;
    b[idx++] = c;
    if (idx == 5) {
      if (!handlePacket(b)) {             // 틀렸으면 다음 0xAA부터 다시 찾는다
        int k = 1;
        while (k < 5 && b[k] != 0xAA) k++;
        idx = 5 - k;
        memmove(b, b + k, idx);
      } else {
        idx = 0;
      }
    }
  }
}

void updateAlerts() {
  if (digitalRead(BUTTON_PIN) == LOW && current.active) {   // BOOT 버튼 = 확인
    current.active = false;
    delay(200);
  }
  if (current.active && millis() - current.start >= current.hold) current.active = false;
  if (!current.active && waiting.active) {
    current = waiting;
    current.start = millis();             // 기다린 알림은 지금부터 시간을 잰다
    waiting.active = false;
  }
}

// ---------- 화면 ----------
void drawCentered(const char* s, int y, bool utf8) {
  int w = utf8 ? u8g2.getUTF8Width(s) : u8g2.getStrWidth(s);
  int x = (128 - w) / 2;
  if (x < 0) x = 0;
  if (utf8) u8g2.drawUTF8(x, y, s);
  else u8g2.drawStr(x, y, s);
}

void drawStatusBar() {
  bool wifi = WiFi.status() == WL_CONNECTED;
  bool pc = lastPcSeen && millis() - lastPcSeen < PC_TIMEOUT_MS;
  u8g2.setFont(u8g2_font_5x8_tr);
  u8g2.drawStr(0, 7, wifi ? "WiFi OK" : "WiFi --");
  u8g2.drawStr(44, 7, pc ? "AI OK" : "AI --");
  char buf[12];
  snprintf(buf, sizeof(buf), "#%lu", (unsigned long)alertCount);
  u8g2.drawStr(128 - u8g2.getStrWidth(buf), 7, buf);
  u8g2.drawHLine(0, 9, 128);
}

void drawIdle() {
  bool wifi = WiFi.status() == WL_CONNECTED;
  bool pc = lastPcSeen && millis() - lastPcSeen < PC_TIMEOUT_MS;
  drawStatusBar();
#if USE_KOREAN
  u8g2.setFont(u8g2_font_unifont_t_korean2);
  drawCentered(!wifi ? "와이파이 연결 중" : (pc ? "듣는 중" : "PC 연결 대기"), 30, true);
#else
  u8g2.setFont(u8g2_font_helvB10_tr);
  drawCentered(!wifi ? "WIFI..." : (pc ? "LISTENING" : "WAIT PC"), 28, false);
#endif
  u8g2.setFont(u8g2_font_6x10_tr);
  if (!wifi) {
    drawCentered(WIFI_SSID, 44, false);
  } else if (!pc) {
    char buf[32];
    snprintf(buf, sizeof(buf), "-> %s:%u", PC_IP, PC_PORT);
    drawCentered(buf, 44, false);
  } else {
    String ip = WiFi.localIP().toString();
    drawCentered(ip.c_str(), 44, false);
  }
  // 소리 크기 막대: -60dB ~ 0dB
  int w = (int)((levelDb + 60) / 60 * 100);
  if (w < 0) w = 0;
  if (w > 100) w = 100;
  u8g2.drawFrame(0, 53, 102, 10);
  u8g2.drawBox(1, 54, w, 8);
  char buf[8];
  snprintf(buf, sizeof(buf), "%ddB", (int)levelDb);
  u8g2.drawStr(105, 62, buf);
}

void drawAlert() {
  uint32_t t = millis() - current.start;
  bool blinkOn = (current.cls == 1) && ((t / 400) % 2 == 0);    // 화재: 0.4초마다 반전
  if (blinkOn) {
    u8g2.drawBox(0, 0, 128, 64);
    u8g2.setDrawColor(0);
  } else {
    u8g2.drawFrame(0, 0, 128, 64);
    u8g2.drawFrame(1, 1, 126, 62);
  }
  u8g2.setFont(u8g2_font_5x8_tr);
  char top[24];
  snprintf(top, sizeof(top), "%s  %lus", current.conf < 80 ? "CHECK?" : "ALERT!", (unsigned long)(t / 1000));
  u8g2.drawStr(4, 9, top);
  if (waiting.active) u8g2.drawStr(100, 9, "+1");

#if USE_KOREAN
  u8g2.setFont(u8g2_font_unifont_t_korean2);
  drawCentered(NAME_KO[current.cls], 28, true);
  u8g2.setFont(u8g2_font_helvB10_tr);
  drawCentered(NAME_EN[current.cls], 43, false);
#else
  u8g2.setFont(u8g2_font_helvB14_tr);
  drawCentered(NAME_EN[current.cls], 36, false);
#endif
  // 신뢰도 막대
  u8g2.drawFrame(4, 50, 90, 9);
  u8g2.drawBox(5, 51, (int)current.conf * 88 / 100, 7);
  u8g2.setFont(u8g2_font_6x10_tr);
  char buf[8];
  snprintf(buf, sizeof(buf), "%u%%", current.conf);
  u8g2.drawStr(98, 58, buf);
  u8g2.setDrawColor(1);
}

void draw() {
  u8g2.clearBuffer();
  if (current.active) drawAlert();
  else drawIdle();
  u8g2.sendBuffer();
}

void bootScreen(const char* line1, const char* line2) {
  u8g2.clearBuffer();
  u8g2.setFont(u8g2_font_helvB14_tr);
  drawCentered("HearU", 22, false);
  u8g2.setFont(u8g2_font_6x10_tr);
  drawCentered(line1, 42, false);
  drawCentered(line2, 56, false);
  u8g2.sendBuffer();
}

// ---------- Wi-Fi ----------
void keepWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  if (millis() - lastWifiTry < 5000) return;
  lastWifiTry = millis();
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);

  u8g2.begin();
  u8g2.setBusClock(400000);
  u8g2.enableUTF8Print();
#if OLED_FLIP
  u8g2.setFlipMode(1);
#endif
  bootScreen("Wi-Fi...", WIFI_SSID);

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);                   // 절전 끄기: UDP 지연·유실 줄이기
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(200);
  lastWifiTry = millis();

  if (WiFi.status() == WL_CONNECTED) {
    String ip = WiFi.localIP().toString();
    Serial.printf("Wi-Fi 연결됨. 장치 IP: %s -> PC %s:%u\n", ip.c_str(), PC_IP, PC_PORT);
    bootScreen(("IP " + ip).c_str(), (String("PC ") + PC_IP).c_str());
  } else {
    Serial.println("Wi-Fi 연결 실패. 계속 다시 시도합니다.");
    bootScreen("Wi-Fi FAIL", "retrying...");
  }
  udp.begin(LOCAL_PORT);
  setupMic();
  delay(2500);                            // 첫 화면(IP)을 읽을 시간
}

void loop() {
  readAndSend();                          // 20ms마다 (I2S가 속도를 맞춤)
  pollUdp();
  pollSerial();
  updateAlerts();
  keepWifi();
  if (millis() - lastDraw >= DRAW_EVERY_MS) {
    lastDraw = millis();
    draw();
  }
}
