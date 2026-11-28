#include <cinttypes>
#include <cstdio>
#include <mutex>
#include <system_error>

#include "driver/gpio.h"
#include "driver/uart.h"
#include "driver/uart_vfs.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.hpp"
#include "switch2_pro.hpp"

#include "protocol.hpp"

namespace {
using namespace mhgu;

constexpr gpio_num_t kBoot = GPIO_NUM_0;
constexpr uart_port_t kPort = UART_NUM_0; // S3 USB-UART bridge.
constexpr int kBaud = 115200;
constexpr int64_t kBootReleaseMs = 50;
constexpr int64_t kBootMaxHoldMs = 1000;
constexpr char kTag[] = "mhgu";

int64_t now_ms() { return esp_timer_get_time() / 1000; }

struct Control {
  explicit Control(espp::Switch2Pro &value) : controller(value) {}

  espp::Switch2Pro &controller;
  std::mutex lock;
  Sequence run;
  MhxxRoute route;
  bool using_route{};
  int run_id{};
  bool boot_pressed{};
  bool boot_inhibited{};
  int64_t boot_start{};
  int64_t boot_last_low{};

  bool running() const { return using_route ? route.active() : run.active(); }

  void stop() {
    if (using_route)
      route.stop();
    else
      run.stop();
  }

  void reply(const Request &request) {
    char output[512];
    int length = 0;
    {
      const std::lock_guard guard(lock);
      const bool streaming = controller.is_input_streaming();
      const bool connected = controller.is_connected();
      const auto now = now_ms();
      const char *error = nullptr;
      switch (request.kind) {
      case Command::Invalid:
        error = "invalid_request";
        break;
      case Command::Ping:
        if (using_route)
          route.keep_alive(now);
        else
          run.keep_alive(now);
        break;
      case Command::Status:
        break;
      case Command::Stop:
        stop();
        if (gpio_get_level(kBoot) == 0)
          boot_inhibited = true;
        controller.set_input_report(report_for({}));
        break;
      case Command::Run:
      case Command::RunMhxxRoute:
        if (!streaming)
          error = "not_streaming";
        else if (running() || boot_inhibited || gpio_get_level(kBoot) == 0)
          error = "busy";
        else {
          const bool is_route = request.kind == Command::RunMhxxRoute;
          const bool started = is_route ? route.start(request.route, now)
                                       : run.start({request.steps.data(), request.count}, now);
          if (!started)
            error = "invalid_duration";
          else {
            using_route = is_route;
            run_id = request.id;
          }
        }
        break;
      }
      if (error) {
        length = std::snprintf(output, sizeof(output),
                               "{\"id\":%d,\"ok\":false,\"error\":\"%s\"}\n",
                               request.id, error);
      } else {
        length = std::snprintf(output, sizeof(output),
                               "{\"id\":%d,\"ok\":true,\"connected\":%s,\"streaming\":%s,"
                               "\"run_id\":%d,\"outcome\":\"%s\",\"route_v1\":true,"
                               "\"route_v2\":true,\"route_confirm\":true,\"route_retry\":true,\"route_phase\":\"%s\","
                               "\"route_remaining_ms\":%d,\"route_wait_frames\":true,"
                               "\"route_remaining_frames\":%d,\"route_open_age_ms\":%" PRId64 ","
                               "\"route_meld_age_ms\":%" PRId64 ",\"route_continue_presses\":%d}\n",
                               request.id, connected ? "true" : "false",
                               streaming ? "true" : "false", run_id,
                               outcome_name(using_route ? route.outcome() : run.outcome()).data(),
                               phase_name(using_route ? route.phase() : RoutePhase::Idle).data(),
                               using_route ? route.confirm_remaining_ms(now) : 0,
                               using_route ? route.confirm_remaining_frames(now) : -1,
                               using_route ? route.open_age_ms(now) : int64_t{-1},
                               using_route ? route.meld_age_ms(now) : int64_t{-1},
                               using_route ? route.continue_presses() : 0);
      }
    }
    if (length > 0 && static_cast<size_t>(length) < sizeof(output)) {
      // Share the console's write lock with logs so each reply remains one line.
      std::fwrite(output, 1, length, stdout);
      std::fflush(stdout);
    }
  }

  void tick() {
    bool wake = false;
    {
      const std::lock_guard guard(lock);
      const auto now = now_ms();
      const bool low = gpio_get_level(kBoot) == 0;
      const bool streaming = controller.is_input_streaming();
      if (low) {
        boot_last_low = now;
        if (!boot_pressed) {
          boot_pressed = true;
          boot_start = now;
          wake = !controller.is_connected();
        }
        if (running()) {
          stop();
          boot_inhibited = true;
        }
        if (!streaming || now - boot_start >= kBootMaxHoldMs)
          boot_inhibited = true;
      } else if (now - boot_last_low >= kBootReleaseMs) {
        boot_pressed = false;
        boot_inhibited = false;
      }

      auto input = using_route ? route.update(now, streaming) : run.update(now, streaming);
      if (low && !boot_inhibited)
        input.button = Button::A;
      controller.set_input_report(report_for(input));
    }
    if (wake)
      controller.wake_console();
  }

  static espp::switch2::Pro2InputReport report_for(Input input) {
    espp::switch2::Pro2InputReport report;
    report.set_power(9, false, false);
    report.set_a(input.button == Button::A);
    report.set_b(input.button == Button::B);
    report.set_x(input.button == Button::X);
    report.set_y(input.button == Button::Y);
    report.set_plus(input.button == Button::Plus);
    report.set_home(input.button == Button::Home);
    report.set_up(input.button == Button::Up);
    report.set_down(input.button == Button::Down);
    report.set_left(input.button == Button::Left);
    report.set_right(input.button == Button::Right);
    report.set_l(input.button == Button::L || input.button == Button::L_R);
    report.set_r(input.button == Button::R || input.button == Button::L_R);
    if (input.stick == Stick::Left)
      report.set_left_stick(input.x / 100.f, input.y / 100.f);
    if (input.stick == Stick::Right)
      report.set_right_stick(input.x / 100.f, input.y / 100.f);
    return report;
  }
};

void serial_task(void *context) {
  auto &control = *static_cast<Control *>(context);
  std::array<char, kMaxLine> line{};
  std::array<uint8_t, 128> chunk{};
  size_t size = 0;
  bool overflow = false;
  while (true) {
    const int count = uart_read_bytes(kPort, chunk.data(), chunk.size(), pdMS_TO_TICKS(25));
    for (int i = 0; i < count; ++i) {
      if (chunk[i] == '\n') {
        control.reply(overflow ? Request{} : parse_request({line.data(), size}));
        size = 0;
        overflow = false;
      } else if (size < line.size()) {
        line[size++] = static_cast<char>(chunk[i]);
      } else {
        overflow = true;
      }
    }
    vTaskDelay(1); // Yield to the input loop even when UART RX holds a backlog.
  }
}

esp_err_t init_serial() {
  const uart_config_t config = {
      .baud_rate = kBaud, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
      .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
      .rx_flow_ctrl_thresh = 0, .rx_glitch_filt_thresh = 0,
      .source_clk = UART_SCLK_DEFAULT, .flags = {},
  };
  ESP_RETURN_ON_ERROR(uart_param_config(kPort, &config), kTag, "UART config failed");
  ESP_RETURN_ON_ERROR(uart_set_pin(kPort, GPIO_NUM_43, GPIO_NUM_44, UART_PIN_NO_CHANGE,
                                  UART_PIN_NO_CHANGE), kTag, "UART pin config failed");
  ESP_RETURN_ON_ERROR(uart_driver_install(kPort, 4096, 0, 0, nullptr, 0), kTag,
                      "UART driver install failed");
  uart_vfs_dev_use_driver(kPort);
  return ESP_OK;
}
} // namespace

extern "C" void app_main() {
  espp::Nvs nvs;
  std::error_code error;
  nvs.init(error);
  if (error) {
    ESP_LOGE(kTag, "NVS init failed: %s", error.message().c_str());
    return;
  }
  gpio_config_t boot{};
  boot.pin_bit_mask = 1ULL << kBoot;
  boot.mode = GPIO_MODE_INPUT;
  boot.pull_up_en = GPIO_PULLUP_ENABLE;
  ESP_ERROR_CHECK(gpio_config(&boot));
  ESP_ERROR_CHECK(init_serial());

  espp::Switch2Pro controller({
      .device_name = "Pro Controller",
      .wake_console_on_boot_enabled = false,
      .log_level = espp::Logger::Verbosity::INFO,
  });
  if (!controller.init()) {
    ESP_LOGE(kTag, "Switch2Pro init failed");
    return;
  }

  static Control control(controller);
  ESP_ERROR_CHECK(xTaskCreate(serial_task, "mhgu_uart", 8192, &control, 1, nullptr) == pdPASS
                      ? ESP_OK : ESP_ERR_NO_MEM);
  ESP_LOGI(kTag, "UART control ready; open Change Grip/Order on Switch 2 to pair");
  for (auto wake = xTaskGetTickCount();;) {
    control.tick();
    xTaskDelayUntil(&wake, pdMS_TO_TICKS(5));
  }
}
