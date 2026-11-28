#include "protocol.hpp"

#include <climits>
#include <initializer_list>
#include <memory>
#include <string>
#include <utility>

#include "cJSON.h"

namespace mhgu {
namespace {

bool bounded(std::string_view line) {
  if (line.size() > kMaxLine || line.find('\0') != line.npos ||
      line.find("\\u0000") != line.npos)
    return false;
  int depth = 0;
  bool in_string = false, escaped = false;
  for (auto ch : line) {
    if (in_string) {
      if (escaped)
        escaped = false;
      else if (ch == '\\')
        escaped = true;
      else if (ch == '"')
        in_string = false;
    } else if (ch == '"') {
      in_string = true;
    } else if (ch == '{' || ch == '[') {
      if (++depth > 3)
        return false;
    } else if ((ch == '}' || ch == ']') && --depth < 0) {
      return false;
    }
  }
  return depth == 0 && !in_string;
}

const cJSON *field(const cJSON *object, const char *name) {
  return cJSON_GetObjectItemCaseSensitive(object, name);
}

bool keys(const cJSON *object, std::initializer_list<std::string_view> allowed) {
  if (!cJSON_IsObject(object))
    return false;
  for (auto item = object->child; item; item = item->next) {
    if (std::ranges::find(allowed, item->string) == allowed.end() ||
        field(object, item->string) != item)
      return false;
  }
  return true;
}

bool integer(const cJSON *item, int min, int max, int &value) {
  if (!cJSON_IsNumber(item) || item->valuedouble != item->valueint ||
      item->valueint < min || item->valueint > max)
    return false;
  value = item->valueint;
  return true;
}

std::string_view string(const cJSON *node) {
  return cJSON_IsString(node) ? node->valuestring : "";
}

Button parse_button(std::string_view name) {
  constexpr std::pair<std::string_view, Button> buttons[] = {
      {"A", Button::A},       {"B", Button::B},         {"X", Button::X},
      {"Y", Button::Y},       {"UP", Button::Up},       {"DOWN", Button::Down},
      {"LEFT", Button::Left}, {"RIGHT", Button::Right}, {"L", Button::L},
      {"R", Button::R},       {"L_R", Button::L_R},    {"PLUS", Button::Plus},
  };
  for (auto [label, value] : buttons)
    if (name == label)
      return value;
  return Button::None;
}

bool parse_step(const cJSON *node, Step &step, bool single = false) {
  if (auto wait = field(node, "wait_ms"))
    return !single && keys(node, {"wait_ms"}) &&
           integer(wait, 1, Sequence::kMaxHoldMs, step.hold_ms);

  if (!keys(node, {"id", "cmd", "button", "stick", "x", "y", "hold_ms", "gap_ms"}) ||
      (!single && (field(node, "id") || field(node, "cmd"))) ||
      !integer(field(node, "hold_ms"), Sequence::kMinInputMs, Sequence::kMaxHoldMs,
               step.hold_ms))
    return false;

  step.gap_ms = 60;
  if (auto gap = field(node, "gap_ms");
      gap && (!integer(gap, 0, Sequence::kMaxHoldMs, step.gap_ms) ||
              !Sequence::valid_gap(step.gap_ms)))
    return false;

  if (auto button = field(node, "button")) {
    step.input.button = parse_button(string(button));
    if (step.input.button == Button::None)
      return false;
  }
  const auto stick_field = field(node, "stick");
  if (!stick_field)
    return step.input.button != Button::None && !field(node, "x") && !field(node, "y");
  const auto stick = string(stick_field);
  if (single || (stick != "LEFT" && stick != "RIGHT"))
    return false;
  step.input.stick = stick == "LEFT" ? Stick::Left : Stick::Right;
  return integer(field(node, "x"), -100, 100, step.input.x) &&
         integer(field(node, "y"), -100, 100, step.input.y);
}

bool parse_route(const cJSON *node, RouteConfig &route) {
  if (!keys(node, {"id", "cmd", "origin", "num_continue", "continue_wait_ms", "wait_ms", "wait_frames"}))
    return false;
  const auto origin = string(field(node, "origin"));
  if (origin == "home")
    route.origin = RouteOrigin::Home;
  else if (origin == "continue")
    route.origin = RouteOrigin::Continue;
  else if (origin == "confirm")
    route.origin = RouteOrigin::Confirm;
  else if (origin == "village")
    route.origin = RouteOrigin::Village;
  else if (origin == "retry")
    route.origin = RouteOrigin::Retry;
  else
    return false;
  if (!integer(field(node, "num_continue"), 0, 10000, route.repeat) ||
      !integer(field(node, "continue_wait_ms"), 0, 900000, route.continue_wait_ms))
    return false;
  const auto ms = field(node, "wait_ms");
  const bool confirm = route.origin == RouteOrigin::Confirm;
  if (const auto frames = field(node, "wait_frames"))
    return !ms && route.origin != RouteOrigin::Village &&
           integer(frames, confirm ? 2 * RouteConfig::kFramesPerSecond : 0,
                   RouteConfig::kMaxWaitFrames, route.wait_frames);
  return integer(ms, confirm ? 2000 : 0, 900000, route.wait_ms);
}

} // namespace

Request parse_request(std::string_view line) {
  Request result{};
  if (!bounded(line))
    return result;
  const std::string input(line);
  const std::unique_ptr<cJSON, decltype(&cJSON_Delete)> json(
      cJSON_ParseWithLengthOpts(input.c_str(), input.size() + 1, nullptr, true),
      cJSON_Delete);
  if (!cJSON_IsObject(json.get()) || !integer(field(json.get(), "id"), 1, INT_MAX, result.id))
    return result;

  const auto cmd = string(field(json.get(), "cmd"));
  if (cmd == "BUTTON") {
    if (parse_step(json.get(), result.steps[0], true)) {
      result.kind = Command::Run;
      result.count = 1;
    }
  } else if (cmd == "RUN_SEQUENCE" && keys(json.get(), {"id", "cmd", "steps"})) {
    const auto steps = field(json.get(), "steps");
    if (!cJSON_IsArray(steps))
      return result;
    for (auto node = steps->child; node; node = node->next) {
      if (result.count == result.steps.size() || !parse_step(node, result.steps[result.count]))
        return result;
      ++result.count;
    }
    if (result.count)
      result.kind = Command::Run;
  } else if (cmd == "RUN_MHXX_ROUTE") {
    if (parse_route(json.get(), result.route))
      result.kind = Command::RunMhxxRoute;
  } else if (keys(json.get(), {"id", "cmd"})) {
    if (cmd == "PING")
      result.kind = Command::Ping;
    else if (cmd == "STATUS")
      result.kind = Command::Status;
    else if (cmd == "STOP" || cmd == "RELEASE_ALL")
      result.kind = Command::Stop;
  }
  return result;
}

std::string_view outcome_name(Outcome outcome) {
  switch (outcome) {
  case Outcome::Idle: return "idle";
  case Outcome::Running: return "running";
  case Outcome::Done: return "done";
  case Outcome::Stopped: return "stopped";
  case Outcome::Disconnected: return "disconnected";
  case Outcome::TimedOut: return "timed_out";
  }
  return "unknown";
}

} // namespace mhgu
