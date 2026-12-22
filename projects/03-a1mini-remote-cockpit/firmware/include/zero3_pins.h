#pragma once

// Orange Pi Zero 3 物理排针编号，不使用 BCM 或 wiringPi 编号。
// TFT_CS 在载板上固定 GND，TFT_BL 固定 3V3，因此不分配/驱动 26#24 与 26#13。
namespace zero3::header26 {
inline constexpr int TFT_SCL = 23;
inline constexpr int TFT_SDA = 19;
inline constexpr int TFT_DC = 7;
inline constexpr int TFT_RES = 11;
inline constexpr int WS2812 = 15;
inline constexpr int EC11_A = 12;
inline constexpr int EC11_B = 26;
inline constexpr int EC11_SW = 16;
inline constexpr int POWER_3V3_PIN = 1;
inline constexpr int POWER_5V_PIN = 2;
}  // namespace zero3::header26

namespace zero3::camera13 {
inline constexpr int POWER_5V_PIN = 1;
inline constexpr int GND_PIN = 2;
inline constexpr int USB_DM_PIN = 3;
inline constexpr int USB_DP_PIN = 4;
}  // namespace zero3::camera13
