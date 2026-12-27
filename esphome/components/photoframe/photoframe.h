#pragma once
#include "esphome/core/component.h"
#include <atomic>

namespace esphome::photoframe {
// Wi-Fi must be initialized but still disabled until the USB secret is loaded.
class Frame : public Component {
 public:
  float get_setup_priority() const override { return setup_priority::AFTER_WIFI; }
  void setup() override;
  void loop() override;
  bool online{false};
  std::atomic<bool> done{false};
 private:
  bool started_{false};
  uint32_t boot_{0};
};
}
