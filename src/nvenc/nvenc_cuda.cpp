/**
 * @file src/nvenc/nvenc_cuda.cpp
 * @brief Definitions for the Linux NVENC encoder fed from CUDA device memory.
 */
#ifdef __linux__
  // this include
  #include "nvenc_cuda.h"

  // standard includes
  #include <dlfcn.h>

  // local includes
  #include "nvenc_utils.h"

namespace NVENC_NAMESPACE {

  namespace {
    /**
     * @brief Bytes per row and number of rows of a planar input surface.
     */
    struct surface_layout_t {
      std::size_t width_bytes;  ///< Bytes per row of the luma plane.
      std::size_t rows;  ///< Rows of all planes stacked vertically.
    };

    /**
     * @brief Compute the stacked-plane layout NVENC expects for a CUDA input surface.
     *
     * @param format Input surface format.
     * @param width Frame width in pixels.
     * @param height Frame height in pixels.
     * @return Surface layout.
     */
    surface_layout_t surface_layout(NV_ENC_BUFFER_FORMAT format, std::size_t width, std::size_t height) {
      switch (format) {
        case NV_ENC_BUFFER_FORMAT_YUV420_10BIT:
          return {width * 2, height * 3 / 2};
        case NV_ENC_BUFFER_FORMAT_YUV444:
          return {width, height * 3};
        case NV_ENC_BUFFER_FORMAT_YUV444_10BIT:
          return {width * 2, height * 3};
        default:
          return {width, height * 3 / 2};
      }
    }
  }  // namespace

  std::unique_ptr<NV_ENCODE_API_FUNCTION_LIST> load_nvenc_library(void *&library) {
    if (!library) {
      library = dlopen("libnvidia-encode.so.1", RTLD_LAZY | RTLD_LOCAL);
      if (!library) {
        BOOST_LOG(error) << "NvEnc: couldn't load libnvidia-encode.so.1: " << dlerror();
        return nullptr;
      }
    }

    auto get_max_version = reinterpret_cast<decltype(NvEncodeAPIGetMaxSupportedVersion) *>(dlsym(library, "NvEncodeAPIGetMaxSupportedVersion"));
    auto create_instance = reinterpret_cast<decltype(NvEncodeAPICreateInstance) *>(dlsym(library, "NvEncodeAPICreateInstance"));
    if (!get_max_version || !create_instance) {
      BOOST_LOG(error) << "NvEnc: missing entry points in NVENC driver library";
      return nullptr;
    }

    uint32_t max_version = 0;
    if (const auto status = get_max_version(&max_version); status != NV_ENC_SUCCESS) {
      BOOST_LOG(error) << "NvEnc: NvEncodeAPIGetMaxSupportedVersion() failed: error " << status;
      return nullptr;
    }
    if (max_version < ((NVENCAPI_MAJOR_VERSION << 4) | NVENCAPI_MINOR_VERSION)) {
      BOOST_LOG(warning) << "NvEnc: driver supports NVENC API " << (max_version >> 4) << "." << (max_version & 0xf)
                         << ", " << NVENCAPI_MAJOR_VERSION << "." << NVENCAPI_MINOR_VERSION << " is required";
      return nullptr;
    }

    auto functions = std::make_unique<NV_ENCODE_API_FUNCTION_LIST>();
    functions->version = NV_ENCODE_API_FUNCTION_LIST_VER;
    if (const auto status = create_instance(functions.get()); status != NV_ENC_SUCCESS) {
      BOOST_LOG(error) << "NvEnc: NvEncodeAPICreateInstance() failed: error " << status;
      return nullptr;
    }

    return functions;
  }

  nvenc_cuda::nvenc_cuda(CUcontext cuda_context):
      nvenc_base(NV_ENC_DEVICE_TYPE_CUDA),
      cuda_context(cuda_context) {
    device = cuda_context;
  }

  nvenc_cuda::~nvenc_cuda() {
    if (encoder) {
      destroy_encoder();
    }
    free_input_surface();

    nvenc.reset();
    if (nvenc_library) {
      dlclose(nvenc_library);
    }
    if (cuda_functions.library) {
      dlclose(cuda_functions.library);
    }
  }

  std::uint64_t nvenc_cuda::get_input_surface() {
    return cuda_surface;
  }

  std::size_t nvenc_cuda::get_input_pitch() {
    return cuda_surface_pitch;
  }

  bool nvenc_cuda::wants_subframe_output() const {
    return true;
  }

  bool nvenc_cuda::init_library() {
    if (nvenc) {
      return true;
    }

    if (!cuda_functions.library) {
      cuda_functions.library = dlopen("libcuda.so.1", RTLD_LAZY | RTLD_LOCAL);
      if (!cuda_functions.library) {
        BOOST_LOG(error) << "NvEnc: couldn't load libcuda.so.1: " << dlerror();
        return false;
      }

      auto load_function = [&]<typename T>(T *&location, const char *symbol) -> bool {
        location = reinterpret_cast<T *>(dlsym(cuda_functions.library, symbol));
        return location != nullptr;
      };
      if (!load_function(cuda_functions.cuCtxPushCurrent, "cuCtxPushCurrent_v2") ||
          !load_function(cuda_functions.cuCtxPopCurrent, "cuCtxPopCurrent_v2") ||
          !load_function(cuda_functions.cuMemAllocPitch, "cuMemAllocPitch_v2") ||
          !load_function(cuda_functions.cuMemFree, "cuMemFree_v2")) {
        BOOST_LOG(error) << "NvEnc: missing CUDA functions in libcuda.so.1";
        return false;
      }
    }

    nvenc = load_nvenc_library(nvenc_library);
    return nvenc != nullptr;
  }

  bool nvenc_cuda::create_and_register_input_buffer() {
    const auto layout = surface_layout(encoder_params.buffer_format, encoder_params.width, encoder_params.height);

    if (cuda_surface && (layout.width_bytes != cuda_surface_width_bytes || layout.rows != cuda_surface_rows)) {
      free_input_surface();
    }

    if (!cuda_surface) {
      if (cuda_functions.cuCtxPushCurrent(cuda_context) != CUDA_SUCCESS) {
        BOOST_LOG(error) << "NvEnc: cuCtxPushCurrent() failed";
        return false;
      }
      const auto status = cuda_functions.cuMemAllocPitch(&cuda_surface, &cuda_surface_pitch, layout.width_bytes, layout.rows, 16);
      CUcontext popped_context;
      cuda_functions.cuCtxPopCurrent(&popped_context);

      if (status != CUDA_SUCCESS) {
        BOOST_LOG(error) << "NvEnc: cuMemAllocPitch() failed: error " << status;
        cuda_surface = 0;
        return false;
      }
      cuda_surface_width_bytes = layout.width_bytes;
      cuda_surface_rows = layout.rows;
    }

    if (!registered_input_buffer) {
      NV_ENC_REGISTER_RESOURCE register_resource = {.version = NV_ENC_REGISTER_RESOURCE_VER};
      register_resource.resourceType = NV_ENC_INPUT_RESOURCE_TYPE_CUDADEVICEPTR;
      register_resource.width = encoder_params.width;
      register_resource.height = encoder_params.height;
      register_resource.pitch = static_cast<uint32_t>(cuda_surface_pitch);
      register_resource.resourceToRegister = reinterpret_cast<void *>(cuda_surface);
      register_resource.bufferFormat = encoder_params.buffer_format;
      register_resource.bufferUsage = NV_ENC_INPUT_IMAGE;

      if (nvenc_failed(nvenc->nvEncRegisterResource(encoder, &register_resource))) {
        BOOST_LOG(error) << "NvEnc: NvEncRegisterResource() failed: " << last_nvenc_error_string;
        return false;
      }

      registered_input_buffer = register_resource.registeredResource;
    }

    return true;
  }

  void nvenc_cuda::free_input_surface() {
    if (!cuda_surface) {
      return;
    }

    if (cuda_functions.cuCtxPushCurrent(cuda_context) == CUDA_SUCCESS) {
      if (cuda_functions.cuMemFree(cuda_surface) != CUDA_SUCCESS) {
        BOOST_LOG(error) << "NvEnc: cuMemFree() failed";
      }
      CUcontext popped_context;
      cuda_functions.cuCtxPopCurrent(&popped_context);
    }

    cuda_surface = 0;
    cuda_surface_pitch = 0;
  }

}  // namespace NVENC_NAMESPACE

namespace nvenc {

  std::unique_ptr<nvenc_cuda_interface> create_nvenc_cuda(void *cuda_context) {
    return std::make_unique<NVENC_NAMESPACE::nvenc_cuda>(static_cast<NVENC_NAMESPACE::CUcontext>(cuda_context));
  }

}  // namespace nvenc
#endif
