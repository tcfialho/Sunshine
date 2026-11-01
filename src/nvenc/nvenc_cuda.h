/**
 * @file src/nvenc/nvenc_cuda.h
 * @brief Declarations for the Linux NVENC encoder fed from CUDA device memory.
 */
#pragma once

#ifdef __linux__
  // local includes
  #include "nvenc_base.h"
  #include "nvenc_cuda_interface.h"

namespace NVENC_NAMESPACE {

  /**
   * @brief Load the NVENC driver library and its function table, checking the driver supports this SDK.
   *
   * @param library `libnvidia-encode.so.1` handle, opened on first use and kept by the caller.
   * @return Function table, or `nullptr` on failure.
   */
  std::unique_ptr<NV_ENCODE_API_FUNCTION_LIST> load_nvenc_library(void *&library);

  /**
   * @brief NVENC encoder that reads frames from a pitched CUDA device buffer.
   *
   * The capture pipeline converts each frame straight into the input surface, so no FFmpeg frame
   * or extra copy sits between conversion and encoding.
   */
  class nvenc_cuda final: public nvenc_base, public ::nvenc::nvenc_cuda_interface {
  public:
    /**
     * @brief Create the encoder for a CUDA context.
     *
     * @param cuda_context Context that owns the input surface and the encode session.
     */
    explicit nvenc_cuda(CUcontext cuda_context);

    ~nvenc_cuda() override;

    std::uint64_t get_input_surface() override;

    std::size_t get_input_pitch() override;

  protected:
    bool init_library() override;

    bool create_and_register_input_buffer() override;

    bool wants_subframe_output() const override;

  private:
    /**
     * @brief Free the input surface if one is allocated.
     */
    void free_input_surface();

    /**
     * @brief CUDA driver entry points used by this class.
     */
    struct {
      void *library = nullptr;  ///< `libcuda.so.1` handle.
      tcuCtxPushCurrent_v2 *cuCtxPushCurrent = nullptr;  ///< cuCtxPushCurrent.
      tcuCtxPopCurrent_v2 *cuCtxPopCurrent = nullptr;  ///< cuCtxPopCurrent.
      tcuMemAllocPitch_v2 *cuMemAllocPitch = nullptr;  ///< cuMemAllocPitch.
      tcuMemFree_v2 *cuMemFree = nullptr;  ///< cuMemFree.
    } cuda_functions;

    void *nvenc_library = nullptr;  ///< `libnvidia-encode.so.1` handle.

    CUcontext cuda_context;  ///< Context owning the input surface.
    CUdeviceptr cuda_surface = 0;  ///< Input surface.
    std::size_t cuda_surface_pitch = 0;  ///< Row pitch of the input surface in bytes.
    std::size_t cuda_surface_width_bytes = 0;  ///< Row width the surface was allocated with.
    std::size_t cuda_surface_rows = 0;  ///< Row count the surface was allocated with.
  };

}  // namespace NVENC_NAMESPACE
#endif
