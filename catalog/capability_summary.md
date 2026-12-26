# Seeed AI-Ready 硬件能力目录（Stage 0 极简速查）

> 总计 **238** 款模块（3D 实模 207 款，E2/E3 精确 CAD 103 款）。
> 用法：先扫本表锁定能力域，再运行 `python3 scripts/query_catalog.py --need "<意图关键词>" --mode cots-modular --top 8` 按需拉取精确 SKU 与 3D 尺寸；库外器件标 `OUT_OF_CATALOG`，严禁编造 SKU。

| 能力域 | 数量 | 代表模块（优先 E2/E3） |
|---|---:|---|
| 无线主控 (XIAO/ESP32/nRF) | 38 | `xiao-esp32c3`, `xiao-esp32c6`, `xiao-esp32-c5` |
| 墨水屏 (ePaper) | 25 | `xiao-7p5-epaper-panel`, `xiao-epaper-display-board-esp32-s3-ee04`, `1-02-flexible-monochrome-eink-epaper-display-with-128x80-px` |
| 环境/温湿度/气体/土壤传感 | 18 | `grove-capacitive-soil-moisture`, `grove-dht20`, `grove-scd41` |
| 语音阵列/扬声器/蜂鸣器 | 17 | `respeaker-lite-2mic`, `grove-buzzer`, `respeaker-flex-circular4-xiao` |
| 免焊扩展板/Shield | 17 | `expansion-board-xiao`, `grove-shield-xiao`, `1-channel-relay-xiao` |
| LED/灯环/灯带/灯条 | 16 | `grove-rgb-led-ring`, `grove-rgb-led-stick`, `led-ws2812b-5050` |
| 舵机/电机/振动执行器 | 16 | `grove-servo`, `scs0009-servo`, `drv8833-2x6-module` |
| 其他通用模块 | 13 | `table-stand-for-sticky`, `bearing-608zz`, `driver-drv8833` |
| 毫米波雷达 (跌倒/呼吸/存在) | 10 | `mr24hpc1-lite-presence`, `mr60bha2`, `mr60fda2` |
| 按键/旋钮/摇杆/触摸输入 | 9 | `grove-rotary-angle-sensor`, `tact-switch-6x6`, `grove-button` |
| 继电器/开关/供电模块 | 9 | `grove-relay`, `battery-holder-18650`, `buck-mp1584` |
| 测距/雷达/超声波/PIR 感应 | 8 | `grove-vl53l0x-tof`, `grove-adjustable-pir`, `grove-mini-pir` |
| LoRa/CAN/RS485/以太网/GNSS | 7 | `grove-125khz-rfid`, `grove-gps-air530`, `grove-lora-e5` |
| OLED/LCD 屏幕 | 7 | `grove-oled-0p66`, `grove-oled-0p96-ssd1315`, `6x10-rgb-ws2812-matrix-xiao` |
| 姿态/IMU/霍尔/磁传感 | 7 | `grove-as5600-rotary`, `grove-hall-sensor`, `grove-imu9dof-lcm20600` |
| 触控彩屏/圆屏 | 4 | `round-display-xiao`, `grove-12key-touch-mpr121-v3`, `grove-lcd-rgb-backlight` |
| 光学/声音/颜色传感 | 4 | `grove-light-sensor`, `grove-loudness-sensor`, `grove-sound-sensor` |
| 电机/舵机/PWM 驱动板 | 4 | `bus-servo-driver-board-xiao`, `grove-16ch-pwm-pca9685`, `grove-i2c-motor-driver-tb6612` |
| 端侧 AI 视觉模组 | 3 | `grove-vision-ai-module-v2`, `ov5640-camera-xiao-esp32s3-sense`, `recamera-2002w` |
| 教学综合套件 | 1 | `grove-beginner-kit-for-arduino` |
| 水泵/雾化/流体执行 | 1 | `cjwp12-pump-kit` |
| 一体化终端/整机 | 1 | `wio-terminal` |
| AI 视觉/语音主控 | 1 | `xiao-esp32s3-sense` |
| Arduino/通用主控 | 1 | `seeeduino-lotus` |
| 超低功耗/穿戴主控 | 1 | `xiao-nrf52840-sense` |

**三档硬件路线**：`cots-modular`（免焊积木版，默认，0 焊接）｜`hybrid-carrier`（定制载板版，2 层载板+外置核心件，省 40–60% 体积）｜`custom-pcb`（全自研 PCB 版）。
