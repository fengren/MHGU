#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <span>

namespace mhgu {

enum class Button { None, A, B, X, Y, Up, Down, Left, Right, L, R, L_R, Plus, Home };
enum class Stick { None, Left, Right };
enum class Outcome { Idle, Running, Done, Stopped, Disconnected, TimedOut };

struct Input {
  Button button{};
  Stick stick{};
  int x{};
  int y{};

  bool operator==(const Input &) const = default;
};

struct Step {
  Input input;
  int hold_ms;
  int gap_ms;
};

class Sequence {
public:
  static constexpr int kMaxSteps = 16;
  static constexpr int kMinInputMs = 40;
  static constexpr int kMaxHoldMs = 5000;
  static constexpr int kMaxRunMs = 30000;
  static constexpr int kLeaseMs = 2000;

  static constexpr bool valid_gap(int ms) {
    return ms == 0 || (ms >= kMinInputMs && ms <= kMaxHoldMs);
  }

  bool start(std::span<const Step> steps, int64_t now) {
    if (active() || steps.empty() || steps.size() > steps_.size())
      return false;
    int total = 0;
    for (auto &step : steps) {
      const bool wait = step.input == Input{};
      if (step.hold_ms < (wait ? 1 : kMinInputMs) || step.hold_ms > kMaxHoldMs ||
          !valid_gap(step.gap_ms))
        return false;
      total += step.hold_ms + step.gap_ms;
    }
    if (total > kMaxRunMs)
      return false;

    std::ranges::copy(steps, steps_.begin());
    count_ = steps.size();
    index_ = 0;
    step_start_ = now;
    lease_deadline_ = now + kLeaseMs;
    outcome_ = Outcome::Running;
    return true;
  }

  void keep_alive(int64_t now) {
    if (active() && now < lease_deadline_)
      lease_deadline_ = now + kLeaseMs;
  }

  Input update(int64_t now, bool streaming) {
    if (active() && !streaming)
      finish(Outcome::Disconnected);
    if (active() && now >= lease_deadline_)
      finish(Outcome::TimedOut);
    while (active()) {
      const Step &step = steps_[index_];
      const int64_t elapsed = now - step_start_;
      if (elapsed < step.hold_ms)
        return step.input;
      if (elapsed < step.hold_ms + step.gap_ms)
        break;
      step_start_ += step.hold_ms + step.gap_ms;
      ++index_;
    }
    if (outcome_ == Outcome::Running && !active())
      finish(Outcome::Done);
    return {};
  }

  bool active() const { return index_ < count_; }
  Outcome outcome() const { return outcome_; }
  void stop() { finish(Outcome::Stopped); }

private:
  void finish(Outcome outcome) {
    count_ = index_ = 0;
    outcome_ = outcome;
  }

  std::array<Step, kMaxSteps> steps_{};
  std::size_t count_{};
  std::size_t index_{};
  int64_t step_start_{};
  int64_t lease_deadline_{};
  Outcome outcome_ = Outcome::Idle;
};

} // namespace mhgu
