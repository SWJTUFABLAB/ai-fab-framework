#include "state_machine.h"

namespace cockpit {

bool hasFault(const Inputs& inputs) noexcept {
    return !inputs.network_connected || !inputs.stream_healthy ||
           !inputs.mqtt_connected || inputs.printer_fault ||
           inputs.temperature_fault;
}

State StateMachine::update(const Inputs& inputs) noexcept {
    // 优先级固定为：故障 > 启动自检 > 远程会话 > 打印 > 待机。
    if (hasFault(inputs)) {
        state_ = State::kAlert;
    } else if (!inputs.boot_complete) {
        state_ = State::kBoot;
    } else if (inputs.remote_session) {
        state_ = State::kRemote;
    } else if (inputs.printing) {
        state_ = State::kPrinting;
    } else {
        state_ = State::kIdle;
    }
    return state_;
}

const char* stateName(State state) noexcept {
    switch (state) {
        case State::kBoot:
            return "BOOT";
        case State::kIdle:
            return "IDLE";
        case State::kPrinting:
            return "PRINTING";
        case State::kRemote:
            return "REMOTE";
        case State::kAlert:
            return "ALERT";
    }
    return "UNKNOWN";
}

}  // namespace cockpit
