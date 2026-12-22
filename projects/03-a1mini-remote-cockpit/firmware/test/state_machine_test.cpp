#include <iostream>
#include <string>

#include "zero3_pins.h"
#include "../src/state_machine.cpp"

namespace {
int failures = 0;
int checks = 0;

void expect(bool condition, const std::string& message) {
    ++checks;
    if (!condition) {
        ++failures;
        std::cerr << "FAIL: " << message << '\n';
    }
}

void expectState(cockpit::StateMachine& machine, const cockpit::Inputs& inputs,
                 cockpit::State expected, const std::string& message) {
    const auto actual = machine.update(inputs);
    expect(actual == expected,
           message + ": expected " + cockpit::stateName(expected) +
               ", got " + cockpit::stateName(actual));
}
}  // namespace

// 编译期锁定 Zero 3 物理引脚，防止换板后沿用旧编号。
static_assert(zero3::header26::TFT_SCL == 23);
static_assert(zero3::header26::TFT_SDA == 19);
static_assert(zero3::header26::TFT_DC == 7);
static_assert(zero3::header26::TFT_RES == 11);
static_assert(zero3::header26::WS2812 == 15);
static_assert(zero3::header26::EC11_A == 12);
static_assert(zero3::header26::EC11_B == 26);
static_assert(zero3::header26::EC11_SW == 16);
static_assert(zero3::header26::POWER_3V3_PIN == 1);
static_assert(zero3::header26::POWER_5V_PIN == 2);
static_assert(zero3::camera13::POWER_5V_PIN == 1);
static_assert(zero3::camera13::GND_PIN == 2);
static_assert(zero3::camera13::USB_DM_PIN == 3);
static_assert(zero3::camera13::USB_DP_PIN == 4);

int main() {
    cockpit::StateMachine machine;
    cockpit::Inputs input;
    expect(machine.state() == cockpit::State::kBoot, "初始状态为 BOOT");
    expectState(machine, input, cockpit::State::kBoot, "自检完成前保持 BOOT");

    input.boot_complete = true;
    expectState(machine, input, cockpit::State::kIdle, "自检完成后进入 IDLE");

    input.printing = true;
    expectState(machine, input, cockpit::State::kPrinting, "打印状态进入 PRINTING");

    input.remote_session = true;
    expectState(machine, input, cockpit::State::kRemote,
                "远程会话优先于打印显示");
    input.remote_session = false;
    expectState(machine, input, cockpit::State::kPrinting,
                "远程会话结束后恢复 PRINTING");
    input.printing = false;
    expectState(machine, input, cockpit::State::kIdle,
                "打印结束后恢复 IDLE");

    input.printing = true;
    input.remote_session = true;
    input.network_connected = false;
    expectState(machine, input, cockpit::State::kAlert,
                "断网故障优先于远程和打印");
    input.network_connected = true;
    input.remote_session = false;
    expectState(machine, input, cockpit::State::kPrinting,
                "网络恢复后回退 PRINTING");

    input.stream_healthy = false;
    expectState(machine, input, cockpit::State::kAlert, "断流进入 ALERT");
    input.stream_healthy = true;
    input.printing = false;
    expectState(machine, input, cockpit::State::kIdle,
                "视频流恢复后回退 IDLE");

    input.printing = true;
    input.mqtt_connected = false;
    expectState(machine, input, cockpit::State::kAlert, "MQTT 掉线进入 ALERT");
    input.mqtt_connected = true;
    expectState(machine, input, cockpit::State::kPrinting,
                "MQTT 恢复后回退 PRINTING");

    input.printer_fault = true;
    expectState(machine, input, cockpit::State::kAlert, "打印机故障进入 ALERT");
    input.printer_fault = false;
    input.temperature_fault = true;
    expectState(machine, input, cockpit::State::kAlert, "温度故障进入 ALERT");
    input.temperature_fault = false;
    input.remote_session = true;
    expectState(machine, input, cockpit::State::kRemote,
                "故障清除且远程仍活跃时恢复 REMOTE");

    input.remote_session = false;
    input.printing = false;
    expectState(machine, input, cockpit::State::kIdle,
                "全部会话结束后恢复 IDLE");

    if (failures != 0) {
        std::cerr << failures << " / " << checks << " 项检查失败\n";
        return 1;
    }
    std::cout << "state_machine_test: " << checks << " 项检查通过\n";
    return 0;
}
