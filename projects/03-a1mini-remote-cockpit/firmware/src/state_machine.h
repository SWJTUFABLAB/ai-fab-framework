#pragma once

namespace cockpit {

enum class State {
    kBoot,
    kIdle,
    kPrinting,
    kRemote,
    kAlert,
};

// 单次采样的全部输入；链路恢复后直接更新对应布尔值。
struct Inputs {
    bool boot_complete{false};
    bool network_connected{true};
    bool stream_healthy{true};
    bool mqtt_connected{true};
    bool printer_fault{false};
    bool temperature_fault{false};
    bool printing{false};
    bool remote_session{false};
};

bool hasFault(const Inputs& inputs) noexcept;
const char* stateName(State state) noexcept;

class StateMachine {
public:
    State update(const Inputs& inputs) noexcept;
    State state() const noexcept { return state_; }

private:
    State state_{State::kBoot};
};

}  // namespace cockpit
