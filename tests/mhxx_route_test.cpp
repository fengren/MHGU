#include <cassert>

#include "mhxx_route.hpp"

using namespace mhgu;

int main() {
  MhxxRoute route;
  assert(route.start({}, 0));
  auto at = [&](int ms) {
    route.keep_alive(ms);
    return route.update(ms, true);
  };
  assert(at(49) == Input{});
  assert(at(50).button == Button::B);
  assert(at(149).button == Button::B && at(150) == Input{});
  for (int ms = 1000; ms <= 6000; ms += 1000)
    at(ms);
  assert(route.open_age_ms(6149) == -1);
  assert(at(6150).button == Button::A);
  assert(route.open_age_ms(6150) == 0);
  for (int ms = 7000; ms <= 18000; ms += 1000)
    at(ms);
  assert(at(18250).button == Button::X && route.phase() == RoutePhase::ContinueWait);
  for (int ms = 19000; ms <= 33000; ms += 1000)
    at(ms);
  assert(route.continue_presses() == 0);
  assert(at(33150).button == Button::A);
  assert(at(33950).button == Button::A);
  assert(route.continue_presses() == 1);
  assert(at(34750) == Input{} && route.phase() == RoutePhase::Load);
  for (int ms = 35000; ms <= 45000; ms += 1000)
    at(ms);
  assert(at(45750) == (Input{.button = Button::R, .stick = Stick::Left, .x = -26, .y = 100}));
  assert(route.phase() == RoutePhase::Meld);
  route.stop();
  assert(route.update(45755, true) == Input{} && route.outcome() == Outcome::Stopped);

  assert(route.start({.origin = RouteOrigin::Continue, .repeat = 1,
                      .continue_wait_ms = 0, .wait_ms = 1200}, 100000));
  assert(at(100000).button == Button::A);
  assert(at(100100).button == Button::A && route.continue_presses() == 1);
  assert(at(100300).button == Button::B);
  assert(at(100600).button == Button::A);
  assert(at(100950).button == Button::A && route.continue_presses() == 2);
  assert(at(101400) == Input{} && route.phase() == RoutePhase::ConfirmWait);
  assert(at(102599) == Input{});
  assert(at(102600).button == Button::A);
  route.update(102601, false);
  assert(route.outcome() == Outcome::Disconnected && !route.active());

  assert(route.start({.origin = RouteOrigin::Village}, 200000));
  assert(route.update(202000, true) == Input{});
  assert(route.outcome() == Outcome::TimedOut);

  assert(route.start({}, 300000));
  int plus_ms = 0;
  int quest_idle_ms = 0;
  int max_quest_idle_ms = 0;
  int final_confirm_count = 0;
  Input previous{};
  for (int elapsed = 0; elapsed < 151410; elapsed += 5) {
    const auto input = at(300000 + elapsed);
    assert(route.active());
    if (elapsed == 53410)
      assert(input.button == Button::A && route.meld_age_ms(300000 + elapsed) == -1);
    if (elapsed == 53610)
      assert(input.button == Button::A && route.meld_age_ms(300000 + elapsed) == 0);
    if (elapsed == 54260)
      assert(route.phase() == RoutePhase::Meld && input.button == Button::A && route.meld_age_ms(300000 + elapsed) == 650);
    if (elapsed == 54560)
      assert(route.phase() == RoutePhase::Meld && input.button == Button::B);
    if (elapsed >= 55660 && elapsed < 56460)
      assert(route.phase() == RoutePhase::Quest && input == Input{});
    if (elapsed == 56460)
      assert(input == (Input{.button = Button::R, .stick = Stick::Left, .x = 100, .y = 100}));
    if (route.phase() == RoutePhase::Quest) {
      plus_ms += input.button == Button::Plus ? 5 : 0;
      quest_idle_ms = input == Input{} ? quest_idle_ms + 5 : 0;
      max_quest_idle_ms = std::max(max_quest_idle_ms, quest_idle_ms);
    }
    if (elapsed >= 147710 && input.button == Button::A && previous.button != Button::A) {
      assert(elapsed == 147710 + final_confirm_count * 1200);
      ++final_confirm_count;
    }
    previous = input;
  }
  assert(plus_ms == 100 && max_quest_idle_ms >= 37000);
  assert(final_confirm_count == 3);
  assert(at(451410) == Input{} && route.outcome() == Outcome::Done);
  assert(route.phase() == RoutePhase::Appraise);
  assert(route.meld_age_ms(451410) == 97800);

  assert(!route.start({.origin = RouteOrigin::Confirm, .wait_ms = 0}, 500000));
  assert(route.start({.origin = RouteOrigin::Confirm, .wait_ms = 3200}, 500000));
  assert(route.meld_age_ms(500000) == -1);
  for (int ms = 0; ms < 3200; ms += 5) {
    assert(at(500000 + ms) == Input{});
    assert(route.confirm_remaining_ms(500000 + ms) == 3200 - ms);
  }
  assert(at(503200).button == Button::A && route.phase() == RoutePhase::Load);
  assert(at(503299).button == Button::A && at(503300) == Input{});
  for (int ms = 504000; ms < 514650; ms += 250)
    assert(at(ms) == Input{});
  assert(at(514650).button == Button::R);
  route.stop();

  assert(route.start({.origin = RouteOrigin::Continue, .continue_wait_ms = 0,
                      .wait_frames = 8}, 600000));
  assert(at(600800) == Input{} && route.confirm_remaining_frames(600800) == 8);
  assert(at(601066) == Input{} && route.confirm_remaining_frames(601066) == 1);
  assert(at(601067).button == Button::A && route.confirm_remaining_frames(601067) == -1);
  route.stop();

  assert(route.start({.origin = RouteOrigin::Retry}, 700000));
  for (int ms = 0; ms < 10450; ms += 5) {
    at(700000 + ms);
    assert(route.open_age_ms(700000 + ms) == -1);
  }
  assert(at(710450).button == Button::A && route.open_age_ms(710450) == 0);
  route.stop();

  assert(route.start({.origin = RouteOrigin::Continue, .repeat = 4, .continue_wait_ms = 0}, 800000));
  for (int ms = 0; ms <= 3200; ms += 5) {
    at(800000 + ms);
    assert(route.continue_presses() == std::min(ms / 600 + 1, 5));
  }
}
