#pragma once

#include <string_view>

#include "mhxx_route.hpp"

namespace mhgu {

inline constexpr size_t kMaxLine = 2048;
enum class Command { Invalid, Ping, Status, Stop, Run, RunMhxxRoute };

struct Request {
  int id{};
  Command kind{};
  std::array<Step, Sequence::kMaxSteps> steps{};
  size_t count{};
  RouteConfig route{};
};

Request parse_request(std::string_view line);
std::string_view outcome_name(Outcome outcome);

} // namespace mhgu
