#include <csignal>
#include <chrono>
#include <iostream>
#include <string_view>
#include <thread>

#include "state_machine.h"

namespace {
volatile std::sig_atomic_t g_stop = 0;

void requestStop(int) {
    g_stop = 1;
}
}  // namespace

int main(int argc, char** argv) {
    const bool once = argc == 2 && std::string_view(argv[1]) == "--once";
    if (argc > 2 || (argc == 2 && !once)) {
        std::cerr << "用法: linux_main [--once]\n";
        return 2;
    }

    std::signal(SIGINT, requestStop);
    std::signal(SIGTERM, requestStop);

    cockpit::Inputs inputs;
    inputs.boot_complete = true;
    cockpit::StateMachine machine;
    cockpit::State previous = machine.state();
    bool first = true;

    // Linux 服务适配层后续在此更新输入；骨架默认进入安全待机态。
    while (!g_stop) {
        const auto current = machine.update(inputs);
        if (first || current != previous) {
            std::cout << cockpit::stateName(current) << std::endl;
            previous = current;
            first = false;
        }
        if (once) {
            break;
        }
        std::this_thread::sleep_for(std::chrono::seconds(1));
    }
    return 0;
}
