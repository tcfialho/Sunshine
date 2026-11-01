/**
 * @file src/nvenc/nvenc_cuda_interface.h
 * @brief Declarations for the SDK-neutral NVENC encoder fed from CUDA device memory.
 */
#pragma once

#ifdef __linux__
  // standard includes
  #include <cstddef>
  #include <cstdint>
  #include <memory>

  // local includes
  #include "nvenc_encoder.h"

namespace nvenc {

  /**
   * @brief Standalone NVENC encoder whose input surface is a pitched CUDA device buffer.
   */
  // Virtual inheritance is required because concrete encoders also inherit their SDK-specific implementation.
  class nvenc_cuda_interface: public virtual nvenc_encoder {  // NOSONAR(cpp:S1011)
  public:
    ~nvenc_cuda_interface() override = default;

    /**
     * @brief Get the CUDA device pointer of the input surface, valid after `create_encoder()`.
     *
     * @return Input surface as a `CUdeviceptr` value.
     */
    virtual std::uint64_t get_input_surface() = 0;

    /**
     * @brief Get the row pitch of the input surface, valid after `create_encoder()`.
     *
     * @return Row pitch in bytes.
     */
    virtual std::size_t get_input_pitch() = 0;
  };

  /**
   * @brief Create an NVENC encoder that reads frames from CUDA device memory.
   *
   * @param cuda_context `CUcontext` the input surface and the encode session belong to.
   * @return Encoder instance, or `nullptr` on failure.
   */
  std::unique_ptr<nvenc_cuda_interface> create_nvenc_cuda(void *cuda_context);

}  // namespace nvenc
#endif
