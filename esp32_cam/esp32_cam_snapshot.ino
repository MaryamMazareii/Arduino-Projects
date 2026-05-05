#include "esp_camera.h"
#include <WiFi.h>
#include <WebServer.h>

// ===== WiFi Configuration =====
const char* ssid = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";

// ===== PIR Sensor Pin =====
#define PIR_PIN 13  // GPIO13 for PIR sensor input

// ===== Camera Pin Definitions (AI-Thinker ESP32-CAM) =====
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// ===== System State =====
WebServer server(80);
volatile bool motionDetected = false;
unsigned long lastMotionTime = 0;
const unsigned long COOLDOWN_MS = 60000;  // 60 seconds cooldown
bool systemActive = false;

// ===== LED Indicator =====
#define LED_PIN 33  // Built-in LED (active low on AI-Thinker)

void initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sscb_sda = SIOD_GPIO_NUM;
  config.pin_sscb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;

  // HQVGA resolution (240x176) - low bandwidth, fast transfer
  config.frame_size = FRAMESIZE_HQVGA;
  config.jpeg_quality = 12;  // 0-63, lower = better quality
  config.fb_count = 1;       // Single frame buffer - no storage

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed with error 0x%x\n", err);
    return;
  }

  // Additional sensor settings for optimization
  sensor_t *s = esp_camera_sensor_get();
  s->set_brightness(s, 0);
  s->set_contrast(s, 0);
  s->set_saturation(s, -2);  // Reduce saturation (we'll convert to grayscale anyway)
  s->set_whitebal(s, 1);
  s->set_awb_gain(s, 1);
  s->set_wb_mode(s, 0);
  s->set_exposure_ctrl(s, 1);
  s->set_aec2(s, 0);
  s->set_gain_ctrl(s, 1);
  s->set_agc_gain(s, 0);
  s->set_gainceiling(s, (gainceiling_t)0);
  s->set_bpc(s, 0);
  s->set_wpc(s, 1);
  s->set_raw_gma(s, 1);
  s->set_lenc(s, 1);
  s->set_hmirror(s, 0);
  s->set_vflip(s, 0);
  s->set_dcw(s, 1);

  Serial.println("Camera initialized successfully");
}

void handleCapture() {
  // Capture image on demand
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) {
    server.send(500, "text/plain", "Camera capture failed");
    return;
  }

  // Send JPEG response with minimal headers
  server.sendHeader("Content-Type", "image/jpeg");
  server.sendHeader("Content-Disposition", "inline");
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send_P(200, "image/jpeg", (const char*)fb->buf, fb->len);

  // Immediately release frame buffer - no storage
  esp_camera_fb_return(fb);
}

void handleStatus() {
  String json = "{";
  json += "\"active\":" + String(systemActive ? "true" : "false") + ",";
  json += "\"motion\":" + String(motionDetected ? "true" : "false") + ",";
  json += "\"uptime\":" + String(millis() / 1000) + ",";
  json += "\"cooldown_remaining\":" + String(systemActive ? max(0UL, COOLDOWN_MS - (millis() - lastMotionTime)) / 1000 : 0);
  json += "}";
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send(200, "application/json", json);
}

void handlePir() {
  // Endpoint to query PIR state directly
  String json = "{\"motion\":" + String(digitalRead(PIR_PIN) == HIGH ? "true" : "false") + "}";
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send(200, "application/json", json);
}

void IRAM_ATTR pirISR() {
  motionDetected = true;
}

void setup() {
  Serial.begin(115200);
  Serial.println("\n===== People Counter ESP32-CAM =====");

  // LED setup
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, HIGH);  // Off (active low)

  // PIR sensor setup
  pinMode(PIR_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIR_PIN), pirISR, RISING);

  // Camera initialization
  initCamera();

  // WiFi connection
  WiFi.begin(ssid, password);
  WiFi.setSleep(false);  // Disable WiFi sleep for low latency

  Serial.print("Connecting to WiFi");
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 30) {
    delay(500);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\nWiFi connected!");
    Serial.print("IP Address: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\nWiFi connection failed! Restarting...");
    ESP.restart();
  }

  // HTTP endpoints
  server.on("/capture", HTTP_GET, handleCapture);
  server.on("/status", HTTP_GET, handleStatus);
  server.on("/pir", HTTP_GET, handlePir);
  server.begin();
  Serial.println("HTTP server started");
  Serial.println("Endpoints: /capture, /status, /pir");
}

void loop() {
  server.handleClient();

  // PIR motion management
  if (motionDetected) {
    motionDetected = false;
    lastMotionTime = millis();
    if (!systemActive) {
      systemActive = true;
      digitalWrite(LED_PIN, LOW);  // LED on
      Serial.println("Motion detected - system ACTIVE");
    }
  }

  // Cooldown logic
  if (systemActive && (millis() - lastMotionTime > COOLDOWN_MS)) {
    systemActive = false;
    digitalWrite(LED_PIN, HIGH);  // LED off
    Serial.println("Cooldown expired - system IDLE");
  }

  delay(1);  // Yield to prevent watchdog reset
}
