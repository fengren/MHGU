#include <cassert>

#include "sequence.hpp"

using namespace mhgu;

int main() {
  Sequence run;
  const Step steps[] = {
      {.input = {.button = Button::A}, .hold_ms = 80, .gap_ms = 50},
      {.input = {.stick = Stick::Left, .x = 50}, .hold_ms = 100, .gap_ms = 50},
  };
  assert(run.start(steps, 100));
  assert(!run.start(steps, 101));
  assert(run.update(179, true).button == Button::A);
  assert(run.update(180, true) == Input{});
  assert(run.update(230, true).x == 50);
  assert(run.update(330, true) == Input{});
  assert(run.update(380, true) == Input{});
  assert(!run.active());
  assert(run.outcome() == Outcome::Done);

  const Step sprint[] = {
      {.input = {.button = Button::R, .stick = Stick::Left, .x = -100}, .hold_ms = 800, .gap_ms = 0},
      {.input = {.button = Button::R}, .hold_ms = 100, .gap_ms = 0},
      {.input = {.button = Button::R, .stick = Stick::Left, .y = 100}, .hold_ms = 500, .gap_ms = 100},
  };
  assert(run.start(sprint, 400));
  assert(run.update(1199, true) == sprint[0].input);
  assert(run.update(1200, true) == sprint[1].input);
  assert(run.update(1300, true) == sprint[2].input);
  run.stop();
  assert(run.update(1310, true) == Input{});

  assert(run.start(steps, 500));
  run.stop();
  assert(run.update(520, true) == Input{});
  assert(!run.active());
  assert(run.outcome() == Outcome::Stopped);

  assert(run.start(steps, 800));
  assert(run.update(810, false) == Input{});
  assert(run.update(820, true) == Input{});
  assert(!run.active());
  assert(run.outcome() == Outcome::Disconnected);

  const Step long_press[] = {
      {.input = {.button = Button::A}, .hold_ms = 5000, .gap_ms = 50},
  };
  assert(run.start(long_press, 1000));
  run.keep_alive(2000);
  assert(run.update(3999, true).button == Button::A);
  assert(run.update(4000, true) == Input{});
  assert(!run.active());
  assert(run.outcome() == Outcome::TimedOut);

  const Step bad[] = {{.input = {.button = Button::A}, .hold_ms = 1, .gap_ms = 0}};
  assert(!run.start(bad, 10000));
  assert(!run.start({}, 10000));
  assert(!run.active());
}
