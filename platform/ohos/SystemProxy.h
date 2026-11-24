#pragma once

#include <cstdint>
#include <functional>
#include <optional>
#include <string>
#include <vector>

namespace OhosSystemProxy {

struct Configuration {
    std::string host;
    uint16_t port {};
    std::vector<std::string> exclusions;
};

std::optional<Configuration> read();
bool start(std::function<void()> schedule_refresh);
void stop();

}
