/*
 * tactile_logger_v0.1.1.ino
 * 의료·미용 시술 촉각 데이터 로거 v0.1.1 (ESP32 DevKitC)
 *
 * 측정   FSR402 필름 압력센서 1채널 + MPU6050 6축 IMU
 * 출력   100 Hz(10 ms 고정 주기) 시리얼 CSV
 *        timestamp_ms,pressure_raw,ax,ay,az,gx,gy,gz
 *        ax·ay·az = g(중력 1.00 기준), gx·gy·gz = dps(도/초)
 *
 * 배선   FSR402 한쪽 다리 → 3V3
 *        FSR402 다른 다리 → GPIO34, 그리고 10 k옴 → GND   (전압 분배)
 *        MPU6050 VCC → 3V3, GND → GND, SDA → GPIO21, SCL → GPIO22
 *
 * 보드   Arduino IDE > 툴 > 보드 > esp32 > "ESP32 Dev Module"
 * 라이브러리  없음 (ESP32 패키지에 포함된 Wire.h 만 사용)
 *
 * 시리얼 명령
 *   m  → 지금 시점을 표시(marker)로 기록. "#MARK,<timestamp_ms>" 한 줄 출력
 *        PC 수집기(collect.py)가 스페이스바를 누를 때 자동으로 보낸다.
 *
 * v0.1 → v0.1.1 변경
 *   · 부팅 시 "#CFG" 줄로 주기·해상도·핀·펌웨어 버전을 내보낸다(데이터 출처 기록용)
 *   · 주석을 한 줄 단위로 보강, 오탈자 수정
 *   · 로직·핀·출력 형식은 v0.1과 동일 (기존 수집기와 호환)
 */

#include <Wire.h>

// ---------------- 사용자가 손대는 설정 ----------------
const int      FSR_PIN     = 34;      // FSR 신호선이 들어오는 ADC 핀 (입력 전용)
const int      I2C_SDA     = 21;      // MPU6050 SDA (ESP32 기본 I2C)
const int      I2C_SCL     = 22;      // MPU6050 SCL
const uint8_t  MPU_ADDR    = 0x68;    // AD0 핀이 LOW일 때의 기본 주소

const uint32_t PERIOD_US   = 10000;   // 10,000 us = 10 ms = 100 Hz
const int      ADC_SAMPLES = 4;       // FSR을 4번 읽어 평균 (잡음 감소)
const float    PULLDOWN_OHM = 10000;  // 전압 분배 저항 값 (기록용, 계산에는 안 씀)

// ---------------- MPU6050 레지스터 주소 ----------------
const uint8_t REG_SMPLRT_DIV   = 0x19;  // 샘플레이트 분주
const uint8_t REG_CONFIG       = 0x1A;  // 저역통과필터
const uint8_t REG_GYRO_CONFIG  = 0x1B;  // 자이로 범위
const uint8_t REG_ACCEL_CONFIG = 0x1C;  // 가속도 범위
const uint8_t REG_ACCEL_XOUT_H = 0x3B;  // 데이터 시작 주소
const uint8_t REG_PWR_MGMT_1   = 0x6B;  // 전원 관리
const uint8_t REG_WHO_AM_I     = 0x75;  // 칩 식별 레지스터

// ±2 g 범위에서 1 g = 16384 LSB, ±250 dps 범위에서 1 dps = 131 LSB
const float ACCEL_SCALE = 16384.0;
const float GYRO_SCALE  = 131.0;

uint32_t nextTick    = 0;   // 다음 샘플을 내보낼 시각(us)
uint32_t markRequest = 0;   // 'm'을 받은 시각(us), 0이면 요청 없음
bool     mpuOK       = false;

// ---------------- I2C 쓰기 도우미 ----------------
void mpuWrite(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(MPU_ADDR);   // 통신 시작
  Wire.write(reg);                    // 쓸 레지스터 주소
  Wire.write(value);                  // 쓸 값
  Wire.endTransmission();             // 전송
}

// ---------------- MPU6050 초기화 ----------------
bool mpuSetup() {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(REG_WHO_AM_I);
  if (Wire.endTransmission(false) != 0) return false;   // 응답 없음 → 배선 문제
  if (Wire.requestFrom((int)MPU_ADDR, 1) != 1) return false;
  uint8_t who = Wire.read();
  if (who != 0x68 && who != 0x70 && who != 0x98) {
    Serial.printf("#WARN WHO_AM_I=0x%02X\n", who);      // 다른 칩이 붙은 경우
    return false;
  }

  mpuWrite(REG_PWR_MGMT_1, 0x00);    // 슬립 해제
  delay(50);                          // 안정화 대기
  mpuWrite(REG_PWR_MGMT_1, 0x01);    // 자이로 X축 PLL을 클록 원본으로 사용
  mpuWrite(REG_SMPLRT_DIV, 0x09);    // 1 kHz / (1+9) = 100 Hz 내부 샘플링
  mpuWrite(REG_CONFIG, 0x03);        // DLPF: 가속도 44 Hz / 자이로 42 Hz
  mpuWrite(REG_GYRO_CONFIG, 0x00);   // ±250 dps
  mpuWrite(REG_ACCEL_CONFIG, 0x00);  // ±2 g
  delay(10);
  return true;
}

// ---------------- FSR 읽기 (4회 평균) ----------------
int readPressure() {
  int sum = 0;
  for (int i = 0; i < ADC_SAMPLES; i++) {
    sum += analogRead(FSR_PIN);      // 0 ~ 4095 (12비트)
  }
  return sum / ADC_SAMPLES;
}

// ---------------- MPU6050에서 14바이트 읽기 ----------------
bool readMPU(int16_t &ax, int16_t &ay, int16_t &az,
             int16_t &gx, int16_t &gy, int16_t &gz) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(REG_ACCEL_XOUT_H);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)MPU_ADDR, 14) != 14) return false;

  uint8_t b[14];
  for (int i = 0; i < 14; i++) b[i] = Wire.read();

  ax = (int16_t)((b[0]  << 8) | b[1]);   // 가속도 X
  ay = (int16_t)((b[2]  << 8) | b[3]);   // 가속도 Y
  az = (int16_t)((b[4]  << 8) | b[5]);   // 가속도 Z (평평히 두면 약 +1 g)
  // b[6], b[7] = 온도 (사용하지 않음)
  gx = (int16_t)((b[8]  << 8) | b[9]);   // 자이로 X
  gy = (int16_t)((b[10] << 8) | b[11]);  // 자이로 Y
  gz = (int16_t)((b[12] << 8) | b[13]);  // 자이로 Z
  return true;
}

// ---------------- 시작 ----------------
void setup() {
  Serial.begin(115200);              // 수집기와 같은 속도
  delay(300);                        // USB 인식 대기
  analogReadResolution(12);          // ADC를 0~4095로
  pinMode(FSR_PIN, INPUT);           // GPIO34는 입력 전용 핀

  Wire.begin(I2C_SDA, I2C_SCL);      // I2C 시작
  Wire.setClock(400000);             // 400 kHz (100 Hz 유지에 충분한 여유)
  mpuOK = mpuSetup();

  // ---- 데이터 출처를 남기는 헤더 (수집기가 CSV 옆 meta로 옮겨 적는다) ----
  Serial.println("#tactile_logger_v0.1.1");
  Serial.printf("#CFG,period_us=%lu,hz=%lu,adc_bits=12,adc_pin=%d,pulldown_ohm=%.0f\n",
                (unsigned long)PERIOD_US,
                (unsigned long)(1000000UL / PERIOD_US),
                FSR_PIN, PULLDOWN_OHM);
  Serial.printf("#mpu6050=%s\n", mpuOK ? "ok" : "not_found");
  Serial.println("timestamp_ms,pressure_raw,ax,ay,az,gx,gy,gz");

  nextTick = micros();               // 첫 주기의 기준점
}

// ---------------- 메인 루프 ----------------
void loop() {
  // 1) 시리얼로 들어온 표시(marker) 요청 확인
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == 'm' || c == 'M') markRequest = micros();
  }

  // 2) 아직 10 ms가 지나지 않았으면 여기서 나간다 (고정 주기)
  uint32_t now = micros();
  if ((int32_t)(now - nextTick) < 0) return;

  // 3) 다음 기준 시각을 10 ms 뒤로 (누적 오차 없이 고정)
  nextTick += PERIOD_US;

  // 4) 3주기 이상 밀렸으면(PC가 바쁜 경우 등) 기준을 지금으로 재정렬
  if ((int32_t)(now - nextTick) > (int32_t)(PERIOD_US * 3)) {
    nextTick = now + PERIOD_US;
  }

  // 5) 표시 요청이 있었으면 한 줄로 내보낸다
  if (markRequest) {
    Serial.printf("#MARK,%.3f\n", markRequest / 1000.0);
    markRequest = 0;
  }

  // 6) 이번 샘플 시각(부팅 후 경과 ms). 71분이 지나면 0으로 돌아간다.
  double t_ms = now / 1000.0;

  // 7) 센서 읽기
  int raw = readPressure();
  int16_t ax = 0, ay = 0, az = 0, gx = 0, gy = 0, gz = 0;
  if (mpuOK && !readMPU(ax, ay, az, gx, gy, gz)) {
    mpuOK = false;                                   // 한 번 실패하면 이후 IMU는 0으로 기록
    Serial.println("#WARN mpu read failed");
  }

  // 8) CSV 한 줄 출력. %.3f 는 소수점 3자리(ms 단위 1 us 해상도)
  Serial.printf("%.3f,%d,%.3f,%.3f,%.3f,%.2f,%.2f,%.2f\n",
                t_ms, raw,
                ax / ACCEL_SCALE, ay / ACCEL_SCALE, az / ACCEL_SCALE,
                gx / GYRO_SCALE,  gy / GYRO_SCALE,  gz / GYRO_SCALE);
}
