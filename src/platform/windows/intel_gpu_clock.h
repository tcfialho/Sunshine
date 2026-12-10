/**
 * @file src/platform/windows/intel_gpu_clock.h
 * @brief Declarations for keeping Intel GPUs at full clock while streaming.
 */
#pragma once

// standard includes
#include <cstdint>

namespace platf::intel_gpu_clock {
  /**
   * @brief Record which GPU drives the display being captured.
   *
   * The first call also restores the clock range left behind by a process that died while streaming.
   *
   * @param vendor_id PCI vendor ID of the capture adapter.
   * @param device_id PCI device ID of the capture adapter.
   */
  void set_capture_device(std::uint32_t vendor_id, std::uint32_t device_id);

  /**
   * @brief Raise the minimum clock of the Intel GPU used for capture to its maximum.
   *
   * At 60 fps capture and Quick Sync encoding are too light for the driver to raise the clock, so every
   * frame is processed at around 300 MHz. Racing to idle instead cuts the encode time to about a third.
   * Does nothing unless the captured display is driven by an Intel GPU. Each call must be paired with restore().
   */
  void raise();

  /**
   * @brief Restore the clock range changed by raise(), once every stream has stopped.
   */
  void restore();
}  // namespace platf::intel_gpu_clock
