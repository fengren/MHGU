#pragma once

#include <string_view>

#include "sequence.hpp"

namespace mhgu {

enum class RouteOrigin { Home, Continue, Confirm, Village, Retry };
enum class RoutePhase { Idle, Closing, Opening, ContinueWait, Selecting, ConfirmWait, Load, Meld, Quest, Appraise };

inline std::string_view phase_name(RoutePhase phase) {
  using enum RoutePhase;
  switch (phase) {
    case Idle: return "idle";
    case Closing: return "closing";
    case Opening: return "opening";
    case ContinueWait: return "continue_wait";
    case Selecting: return "selecting";
    case ConfirmWait: return "confirm_wait";
    case Load: return "loading";
    case Meld: return "meld";
    case Quest: return "quest";
    case Appraise: return "appraise";
  }
  return "idle";
}

struct RouteConfig {
  static constexpr int kFramesPerSecond = 30;
  static constexpr int kMaxWaitFrames = 900 * kFramesPerSecond;
  static constexpr int frame_wait_ms(int frames) {
    // On a millisecond clock, choose the first tick that is not before the target frame.
    return (frames * 1000 + kFramesPerSecond - 1) / kFramesPerSecond;
  }

  RouteOrigin origin = RouteOrigin::Home;
  int repeat = 0;
  int continue_wait_ms = 14900;
  int wait_ms = 0;
  int wait_frames = -1;
};

// Replay the user's sketch as runs of identical reports. Repetition and long
// waits share the same device clock with the next input, without a serial seam.
class MhxxRoute {
public:
  bool start(const RouteConfig &config, int64_t now) {
    if (active() || config.repeat < 0 || config.repeat > 10000 ||
        config.continue_wait_ms < 0 || config.continue_wait_ms > 900000 ||
        config.wait_ms < 0 || config.wait_ms > 900000 ||
        config.wait_frames < -1 || config.wait_frames > RouteConfig::kMaxWaitFrames ||
        (config.wait_frames >= 0 && (config.wait_ms != 0 || config.origin == RouteOrigin::Village)))
      return false;
    const int wait_ms = config.wait_frames < 0 ? config.wait_ms : RouteConfig::frame_wait_ms(config.wait_frames);
    if (config.origin == RouteOrigin::Confirm && wait_ms < 2000)
      return false;
    count_ = index_ = 0;
    overflow_ = false;
    opened_at_ms_ = -1;
    meld_at_ms_ = -1;
    last_continue_press_at_ms_ = -1;
    continue_presses_ = 0;
    continue_cycle_group_ = continue_entry_group_ = groups_.size();
    confirm_wait_frames_ = config.wait_frames;
    if (config.origin == RouteOrigin::Retry) {
      phase_ = RoutePhase::Closing;
      tap(Button::Home, 1000);
      tap(Button::X, 650);
      tap(Button::Right, 150); // Select Close in the Switch confirmation dialog.
      tap(Button::A, 1700);
    }
    if (config.origin == RouteOrigin::Home || config.origin == RouteOrigin::Retry) {
      phase_ = RoutePhase::Opening;
      wait(50);
      tap(Button::B, 500, 10);
      tap(Button::A, 200, 40);
    }
    if (config.origin == RouteOrigin::Confirm) {
      phase_ = RoutePhase::ConfirmWait;
      wait(wait_ms); // Preserve the manually verified screen: no X or A during the wait.
      phase_ = RoutePhase::Load;
      tap(Button::A, 250);
      wait(11000);
    } else if (config.origin != RouteOrigin::Village) {
      phase_ = RoutePhase::ContinueWait;
      keep_awake(config.continue_wait_ms);
      phase_ = RoutePhase::Selecting;
      if (config.repeat > 0)
        continue_cycle_group_ = count_;
      add({{Button::A}, 150, 150}, {{Button::B}, 150, 150}, config.repeat);
      continue_entry_group_ = count_;
      tap(Button::A, 250, 2);
      phase_ = RoutePhase::ConfirmWait;
      keep_awake(wait_ms);
      phase_ = RoutePhase::Load;
      tap(Button::A, 250, 2);
      wait(11000);
    }
    meld();
    quest();
    appraise();
    if (overflow_) {
      count_ = 0;
      return false;
    }
    phase_ = groups_[0].phase;
    group_start_ = now;
    lease_deadline_ = now + Sequence::kLeaseMs;
    outcome_ = Outcome::Running;
    return true;
  }

  bool active() const { return index_ < count_; }
  Outcome outcome() const { return outcome_; }
  RoutePhase phase() const { return phase_; }
  void stop() { finish(Outcome::Stopped); }

  int64_t open_age_ms(int64_t now) const { return opened_at_ms_ < 0 ? -1 : now - opened_at_ms_; }
  int64_t meld_age_ms(int64_t now) const { return meld_at_ms_ < 0 ? -1 : now - meld_at_ms_; }
  int continue_presses() const { return continue_presses_; }

  int confirm_remaining_ms(int64_t now) const {
    if (!active() || phase_ != RoutePhase::ConfirmWait)
      return 0;
    auto end = group_start_;
    for (std::size_t i = index_; i < count_ && groups_[i].phase == RoutePhase::ConfirmWait; ++i)
      end += groups_[i].duration();
    return static_cast<int>(std::max<int64_t>(0, end - now));
  }

  int confirm_remaining_frames(int64_t now) const {
    if (!active() || phase_ != RoutePhase::ConfirmWait || confirm_wait_frames_ < 0)
      return -1;
    const int span = RouteConfig::frame_wait_ms(confirm_wait_frames_);
    const int elapsed = span - std::min(span, confirm_remaining_ms(now));
    return std::max(0, confirm_wait_frames_ - elapsed * RouteConfig::kFramesPerSecond / 1000);
  }

  void keep_alive(int64_t now) {
    if (active() && now < lease_deadline_)
      lease_deadline_ = now + Sequence::kLeaseMs;
  }

  Input update(int64_t now, bool streaming) {
    if (active() && !streaming)
      finish(Outcome::Disconnected);
    if (active() && now >= lease_deadline_)
      finish(Outcome::TimedOut);
    while (active()) {
      const auto &group = groups_[index_];
      const int primary = group.first.hold_ms + group.first.gap_ms;
      const int cycle = primary + group.second.hold_ms + group.second.gap_ms;
      const int repeated_ms = cycle * group.repeat;
      const int duration = group.duration();
      const auto elapsed = now - group_start_;
      phase_ = group.phase;
      if (elapsed < repeated_ms) {
        const auto offset = elapsed % cycle;
        if (offset < group.first.hold_ms) {
          // Only the first A after the A/B cycles enters Continue; the next A selects the save.
          if (index_ == continue_cycle_group_ || (index_ == continue_entry_group_ && elapsed < cycle)) {
            const auto press_at = now - offset;
            if (press_at != last_continue_press_at_ms_) {
              last_continue_press_at_ms_ = press_at;
              ++continue_presses_;
            }
          }
          if (phase_ == RoutePhase::Opening && group.first.input.button == Button::A && opened_at_ms_ < 0)
            opened_at_ms_ = now;
          if (index_ == meld_confirm_group_ && elapsed / cycle == group.repeat - 1 && meld_at_ms_ < 0)
            meld_at_ms_ = now;
          return group.first.input;
        }
        if (offset >= primary && offset - primary < group.second.hold_ms)
          return group.second.input;
        return {};
      }
      if (elapsed < duration)
        return {};
      group_start_ += duration;
      ++index_;
    }
    if (outcome_ == Outcome::Running)
      finish(Outcome::Done);
    return {};
  }

private:
  struct Group {
    Step first{};
    Step second{};
    int repeat{};
    int tail{};
    RoutePhase phase{};

    int duration() const {
      return (first.hold_ms + first.gap_ms + second.hold_ms + second.gap_ms) * repeat + tail;
    }
  };

  void finish(Outcome outcome) {
    index_ = count_;
    outcome_ = outcome;
  }

  void add(Step first, Step second = {}, int repeat = 1, int tail = 0) {
    if (repeat == 0)
      return;
    if (count_ == groups_.size()) {
      overflow_ = true;
      return;
    }
    groups_[count_++] = {first, second, repeat, tail, phase_};
  }

  void tap(Button button, int gap = 0, int repeat = 1) {
    add({{button}, 100, gap}, {}, repeat, 100);
  }

  void wait(int ms) {
    if (ms > 0)
      add({{}, ms, 0});
  }

  void keep_awake(int ms) {
    if (ms <= 10000) {
      wait(ms);
      return;
    }
    add({{Button::X}, 100, 4900}, {}, ms / 5000);
    wait(ms % 5000);
  }

  void tilt(int x, int y, int ms, bool sprint = false) {
    const auto button = sprint ? Button::R : Button::None;
    add({{button, Stick::Left, x, y}, ms, 0}, {{button}, 100, 0});
  }

  void meld() {
    using enum Button;
    phase_ = RoutePhase::Meld;
    tilt(-26, 100, 3300, true);  // Approach the melder slightly farther to the left.
    tap(A, 100);
    tap(B, 250, 6);
    tap(A, 100);
    tap(Up);
    tap(A, 10);
    tap(A, 10);
    tap(Down, 10);
    tap(A, 10);
    tap(Down, 10);
    tap(A, 10);
    meld_confirm_group_ = count_;  // The last A of this pair selects Yes on the payment prompt.
    tap(A, 100, 2);
    wait(350);
    tap(A, 100);  // Dismiss the confirmation shown after submitting the charms.
    tap(B, 100, 5);
  }

  void quest() {
    using enum Button;
    phase_ = RoutePhase::Quest;
    wait(800);  // Let the melder's dialog close before moving.
    tilt(100, 100, 1500, true);
    tap(A, 250, 3);
    tap(B, 250, 4);
    wait(100);
    tap(Up);
    tap(A, 100);
    tap(Down);
    tap(A, 100);
    tap(Down, 50, 3);
    tap(A, 50, 5);
    tap(B, 250, 4);
    tilt(-100, 0, 800, true);
    tilt(0, 100, 2300, true);
    tap(A, 50, 5);
    wait(16000);
    tap(Plus, 250);
    tap(A, 250, 2);
    tap(Down, 50, 2);
    tap(A, 250);
    tap(Right);
    tap(A, 250, 4);
    wait(37000);
    tap(Up);
    tap(A, 250);
    tap(Left);
    tap(A, 250, 5);
    tap(B, 250);
    tap(A, 250);
    wait(10000);
  }

  void appraise() {
    using enum Button;
    phase_ = RoutePhase::Appraise;
    tap(X, 250);
    tap(A, 250, 2);
    wait(3000);
    tilt(100, 0, 700);
    tap(A, 250, 2);
    tap(B, 250, 2);
    wait(100);
    tap(A, 250);
    tap(Down, 50, 3);
    tap(A, 250);
    tap(Down, 50);
    // Give the appraisal menu and result screen time to accept each confirmation.
    tap(A, 1100, 3);
  }

  std::array<Group, 71> groups_{};
  std::size_t count_{};
  std::size_t index_{};
  std::size_t meld_confirm_group_{};
  std::size_t continue_cycle_group_{};
  std::size_t continue_entry_group_{};
  int64_t group_start_{};
  int64_t lease_deadline_{};
  int64_t opened_at_ms_{-1};
  int64_t meld_at_ms_{-1};
  int64_t last_continue_press_at_ms_{-1};
  int continue_presses_{};
  int confirm_wait_frames_{-1};
  RoutePhase phase_{};
  Outcome outcome_{};
  bool overflow_{};
};

} // namespace mhgu
