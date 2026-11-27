#include <cassert>
#include <string>

#include "protocol.hpp"

using namespace mhgu;

int main() {
  auto ping = parse_request(R"({"id":7,"cmd":"PING"})");
  assert(ping.id == 7 && ping.kind == Command::Ping);
  auto stop = parse_request(R"({"id":8,"cmd":"STOP"})");
  assert(stop.kind == Command::Stop);
  assert(parse_request(R"({"id":9,"cmd":"RELEASE_ALL"})").kind == Command::Stop);

  auto button = parse_request(R"({"id":3,"cmd":"BUTTON","button":"A","hold_ms":80})");
  assert(button.kind == Command::Run && button.count == 1);
  assert(button.steps[0].input.button == Button::A);
  assert(button.steps[0].hold_ms == 80 && button.steps[0].gap_ms == 60);

  auto sequence = parse_request(R"({"id":4,"cmd":"RUN_SEQUENCE","steps":[{"stick":"RIGHT","x":25,"y":-75,"hold_ms":500},{"wait_ms":20}]})");
  assert(sequence.kind == Command::Run && sequence.count == 2);
  assert(sequence.steps[0].input == (Input{.stick = Stick::Right, .x = 25, .y = -75}));
  assert(sequence.steps[1].input == Input{} && sequence.steps[1].hold_ms == 20);

  auto bad = parse_request(R"({"id":5,"cmd":"RUN_SEQUENCE","steps":[{"button":"A","hold_ms":80},{"button":"UNKNOWN","hold_ms":80}]})");
  assert(bad.id == 5 && bad.kind == Command::Invalid);
  assert(parse_request(R"({"id":5,"cmd":"BUTTON","button":"A","hold_ms":41.5})").kind == Command::Invalid);
  assert(parse_request(R"({"id":5,"cmd":"BUTTON","button":"A\u0000B","hold_ms":80})").kind == Command::Invalid);
  assert(parse_request(R"({"id":5,"cmd":"BUTTON","stick":"RIGHT","x":0,"y":101,"hold_ms":80})").kind == Command::Invalid);
  assert(parse_request(R"({"id":5,"cmd":"BUTTON","button":"A","button":"B","hold_ms":80})").kind == Command::Invalid);
  assert(parse_request(R"({"id":5,"cmd":"STOP"} extra)").kind == Command::Invalid);
  assert(parse_request(std::string(200, '[') + std::string(200, ']')).kind == Command::Invalid);
}
