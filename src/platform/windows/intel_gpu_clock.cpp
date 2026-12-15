/**
 * @file src/platform/windows/intel_gpu_clock.cpp
 * @brief Definitions for keeping Intel GPUs at full clock while streaming.
 */
// standard includes
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <system_error>
#include <thread>
#include <utility>
#include <vector>

// platform includes
#include <Windows.h>

// local includes
#include "intel_gpu_clock.h"
#include "src/logging.h"
#include "src/platform/common.h"

using namespace std::literals;

namespace platf::intel_gpu_clock {
  namespace {
    constexpr std::uint32_t VENDOR_ID_INTEL = 0x8086;

    // Subset of the oneAPI Level Zero Sysman ABI (zes_api.h). The loader ships with the Intel graphics driver.
    using result_t = std::int32_t;  ///< ze_result_t, zero on success.
    using handle_t = void *;  ///< Opaque driver, device or frequency domain handle.

    /// zes_freq_range_t, in MHz.
    struct freq_range_t {
      double min;  ///< Minimum clock.
      double max;  ///< Maximum clock.
    };

    /// zes_freq_properties_t.
    struct freq_properties_t {
      std::int32_t stype;  ///< Structure type.
      void *next;  ///< Extension chain.
      std::int32_t type;  ///< Frequency domain, zero for the GPU core.
      std::uint8_t on_subdevice;  ///< Whether the domain belongs to a sub-device.
      std::uint32_t subdevice_id;  ///< Sub-device identifier.
      std::uint8_t can_control;  ///< Whether the range can be changed.
      std::uint8_t throttle_event;  ///< Whether throttle events are supported.
      double min;  ///< Minimum hardware clock in MHz.
      double max;  ///< Maximum hardware clock in MHz.
    };

    /// Leading fields of zes_device_properties_t, with room for the fields that follow.
    struct device_properties_t {
      std::int32_t stype;  ///< Structure type.
      void *next;  ///< Extension chain.
      std::int32_t core_stype;  ///< Structure type of the embedded ze_device_properties_t.
      void *core_next;  ///< Extension chain of the embedded structure.
      std::int32_t type;  ///< Device type.
      std::uint32_t vendor_id;  ///< PCI vendor ID.
      std::uint32_t device_id;  ///< PCI device ID.
      std::uint8_t remaining[4096];  ///< Fields we don't read.
    };

    constexpr std::int32_t STRUCTURE_TYPE_DEVICE_PROPERTIES = 0x1;
    constexpr std::int32_t STRUCTURE_TYPE_CORE_DEVICE_PROPERTIES = 0x3;
    constexpr std::int32_t STRUCTURE_TYPE_FREQ_PROPERTIES = 0x9;
    constexpr std::int32_t FREQ_DOMAIN_GPU = 0;

    using init_fn = result_t(__cdecl *)(std::uint32_t);  ///< zesInit.
    using enumerate_drivers_fn = result_t(__cdecl *)(std::uint32_t *, handle_t *);  ///< zesDriverGet.
    using enumerate_fn = result_t(__cdecl *)(handle_t, std::uint32_t *, handle_t *);  ///< zesDeviceGet and zesDeviceEnumFrequencyDomains.
    using get_properties_fn = result_t(__cdecl *)(handle_t, freq_properties_t *);  ///< zesFrequencyGetProperties.
    using get_device_properties_fn = result_t(__cdecl *)(handle_t, device_properties_t *);  ///< zesDeviceGetProperties.
    using get_range_fn = result_t(__cdecl *)(handle_t, freq_range_t *);  ///< zesFrequencyGetRange.
    using set_range_fn = result_t(__cdecl *)(handle_t, const freq_range_t *);  ///< zesFrequencySetRange.

    /// Entry points resolved from the Level Zero loader.
    struct api_t {
      init_fn init;  ///< zesInit.
      enumerate_drivers_fn get_drivers;  ///< zesDriverGet.
      enumerate_fn get_devices;  ///< zesDeviceGet.
      enumerate_fn get_domains;  ///< zesDeviceEnumFrequencyDomains.
      get_properties_fn get_properties;  ///< zesFrequencyGetProperties.
      get_device_properties_fn get_device_properties;  ///< zesDeviceGetProperties.
      get_range_fn get_range;  ///< zesFrequencyGetRange.
      set_range_fn set_range;  ///< zesFrequencySetRange.
    };

    struct changed_domain_t {
      handle_t domain;
      freq_range_t previous;
      double target;
    };

    std::atomic<std::uint32_t> capture_device_id {0};
    std::mutex state_mutex;
    std::condition_variable watchdog_cv;
    bool watchdog_running = false;
    std::thread watchdog_thread;
    int users = 0;  ///< Streams that asked for the raised clock. Protected by state_mutex.
    std::vector<changed_domain_t> changed_domains;  ///< Ranges to restore. Protected by state_mutex.

    const api_t *load_api();

    void start_watchdog_locked() {
      if (watchdog_running || changed_domains.empty()) {
        return;
      }
      watchdog_running = true;
      watchdog_thread = std::thread([]() {
        std::unique_lock lock {state_mutex};
        while (watchdog_running) {
          if (watchdog_cv.wait_for(lock, std::chrono::seconds(5), []() {
                return !watchdog_running;
              })) {
            break;
          }
          const auto *api = load_api();
          if (!api) {
            continue;
          }
          for (const auto &entry : changed_domains) {
            freq_range_t current {};
            if (api->get_range(entry.domain, &current) == 0 && current.min + 1.0 < entry.target) {
              const freq_range_t raised {entry.target, entry.target};
              if (api->set_range(entry.domain, &raised) == 0) {
                BOOST_LOG(info) << "Intel GPU clock watchdog restored minimum clock from "sv << current.min << " to "sv << entry.target << " MHz"sv;
              }
            }
          }
        }
      });
    }

    void stop_watchdog(std::unique_lock<std::mutex> &lock) {
      if (!watchdog_running) {
        return;
      }
      watchdog_running = false;
      watchdog_cv.notify_all();
      auto thread = std::move(watchdog_thread);
      lock.unlock();
      if (thread.joinable()) {
        thread.join();
      }
      lock.lock();
    }

    /**
     * @brief Get the file that remembers the original range, so it survives a crash while streaming.
     *
     * @return Path of the state file.
     */
    std::filesystem::path state_file() {
      return platf::appdata() / "intel_gpu_clock.state";
    }

    /**
     * @brief Load and initialize Level Zero Sysman once.
     *
     * @return Resolved entry points, or nullptr when Sysman is unavailable.
     */
    const api_t *load_api() {
      static api_t api {};
      static const bool loaded = []() {
        HMODULE loader = LoadLibraryExA("ze_loader.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!loader) {
          return false;
        }
        api.init = (init_fn) GetProcAddress(loader, "zesInit");
        api.get_drivers = (enumerate_drivers_fn) GetProcAddress(loader, "zesDriverGet");
        api.get_devices = (enumerate_fn) GetProcAddress(loader, "zesDeviceGet");
        api.get_domains = (enumerate_fn) GetProcAddress(loader, "zesDeviceEnumFrequencyDomains");
        api.get_properties = (get_properties_fn) GetProcAddress(loader, "zesFrequencyGetProperties");
        api.get_device_properties = (get_device_properties_fn) GetProcAddress(loader, "zesDeviceGetProperties");
        api.get_range = (get_range_fn) GetProcAddress(loader, "zesFrequencyGetRange");
        api.set_range = (set_range_fn) GetProcAddress(loader, "zesFrequencySetRange");
        return api.init && api.get_drivers && api.get_devices && api.get_domains && api.get_properties &&
               api.get_device_properties && api.get_range && api.set_range && api.init(0) == 0;
      }();
      return loaded ? &api : nullptr;
    }

    /**
     * @brief Run a Level Zero two-call enumeration.
     *
     * @tparam F Type of the enumeration callable.
     * @param enumerate Callable taking the count and the output array.
     * @return Enumerated handles, empty on failure.
     */
    template<class F>
    std::vector<handle_t> list(F &&enumerate) {
      std::uint32_t count = 0;
      if (enumerate(&count, nullptr) != 0 || count == 0) {
        return {};
      }
      std::vector<handle_t> handles(count);
      if (enumerate(&count, handles.data()) != 0) {
        return {};
      }
      handles.resize(count);
      return handles;
    }

    /**
     * @brief Raise the minimum clock of one frequency domain, remembering its previous range.
     *
     * @param api Level Zero entry points.
     * @param domain Frequency domain to change.
     * @return True when the clock was raised.
     */
    bool raise_domain(const api_t &api, handle_t domain) {
      freq_properties_t properties {};
      properties.stype = STRUCTURE_TYPE_FREQ_PROPERTIES;
      freq_range_t previous {};
      if (api.get_properties(domain, &properties) != 0 || properties.type != FREQ_DOMAIN_GPU || !properties.can_control ||
          api.get_range(domain, &previous) != 0) {
        return false;
      }

      // A state file means that the process died while streaming, so the current range is ours
      std::uint32_t saved_device = 0;
      freq_range_t saved {};
      const bool has_saved = (std::ifstream {state_file()} >> saved_device >> saved.min >> saved.max) && saved_device == capture_device_id;
      if (has_saved) {
        previous = saved;
      }

      // Limits are negative when there is none
      const double target = previous.max > 0 ? previous.max : properties.max;
      if (previous.min >= target) {
        return false;
      }

      // Never raise the clock without a way back, and leave an existing record alone in case we die again
      if (!has_saved && !(std::ofstream {state_file()} << capture_device_id << ' ' << previous.min << ' ' << previous.max << std::flush)) {
        BOOST_LOG(warning) << "Couldn't save the Intel GPU clock range, leaving it unchanged"sv;
        return false;
      }
      const freq_range_t raised {target, target};
      if (const auto result = api.set_range(domain, &raised); result != 0) {
        BOOST_LOG(warning) << "Couldn't raise the Intel GPU clock: "sv << result;
        std::error_code ec;
        std::filesystem::remove(state_file(), ec);
        return false;
      }
      changed_domains.push_back({domain, previous, target});
      BOOST_LOG(info) << "Intel GPU minimum clock raised from "sv << previous.min << " to "sv << target << " MHz while streaming"sv;
      return true;
    }
  }  // namespace

  void set_capture_device(std::uint32_t vendor_id, std::uint32_t device_id) {
    capture_device_id = vendor_id == VENDOR_ID_INTEL ? device_id : 0;
    if (vendor_id != VENDOR_ID_INTEL) {
      return;
    }

    static std::once_flag recovered;
    std::call_once(recovered, []() {
      if (std::error_code ec; std::filesystem::exists(state_file(), ec)) {
        BOOST_LOG(info) << "Restoring the Intel GPU clock after an unexpected exit"sv;
        raise();
        restore();
      }
    });
  }

  void raise() {
    std::lock_guard lock {state_mutex};
    ++users;
    const std::uint32_t wanted_device = capture_device_id;
    if (wanted_device == 0 || !changed_domains.empty()) {
      return;
    }
    const auto *api = load_api();
    if (!api) {
      BOOST_LOG(debug) << "Intel GPU clock control is not available"sv;
      return;
    }

    std::vector<std::pair<handle_t, std::uint32_t>> devices;
    for (auto driver : list([&](std::uint32_t *count, handle_t *out) {
           return api->get_drivers(count, out);
         })) {
      for (auto device : list([&](std::uint32_t *count, handle_t *out) {
             return api->get_devices(driver, count, out);
           })) {
        device_properties_t properties {};
        properties.stype = STRUCTURE_TYPE_DEVICE_PROPERTIES;
        properties.core_stype = STRUCTURE_TYPE_CORE_DEVICE_PROPERTIES;
        const bool known = api->get_device_properties(device, &properties) == 0;
        devices.emplace_back(device, known ? properties.device_id : 0);
      }
    }

    // Some drivers leave the PCI IDs empty, which is only unambiguous with a single device
    if (devices.size() > 1) {
      std::erase_if(devices, [&](const auto &device) {
        return device.second != wanted_device;
      });
    }
    if (devices.size() != 1 || (devices[0].second != 0 && devices[0].second != wanted_device)) {
      BOOST_LOG(debug) << "Couldn't tell which Intel GPU is capturing, leaving its clock unchanged"sv;
      return;
    }

    for (auto domain : list([&](std::uint32_t *count, handle_t *out) {
           return api->get_domains(devices[0].first, count, out);
         })) {
      if (raise_domain(*api, domain)) {
        start_watchdog_locked();
        break;
      }
    }
  }

  void restore() {
    std::unique_lock lock {state_mutex};
    if (users == 0 || --users > 0) {
      return;
    }
    stop_watchdog(lock);
    if (changed_domains.empty()) {
      return;
    }
    bool restored = true;
    for (const auto &entry : changed_domains) {
      if (const auto result = load_api()->set_range(entry.domain, &entry.previous); result != 0) {
        BOOST_LOG(warning) << "Couldn't restore the Intel GPU clock: "sv << result;
        restored = false;
      }
    }
    changed_domains.clear();
    if (restored) {
      std::error_code ec;
      std::filesystem::remove(state_file(), ec);
    }
  }
}  // namespace platf::intel_gpu_clock
