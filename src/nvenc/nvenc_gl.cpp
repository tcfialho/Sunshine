/**
 * @file src/nvenc/nvenc_gl.cpp
 * @brief Definitions for the Linux NVENC encoder fed from an OpenGL texture.
 */
#ifdef __linux__
  // this include
  #include "nvenc_gl.h"

  // standard includes
  #include <dlfcn.h>

  // local includes
  #include "nvenc_cuda.h"

namespace NVENC_NAMESPACE {

  nvenc_gl::nvenc_gl():
      nvenc_base(NV_ENC_DEVICE_TYPE_OPENGL) {
  }

  nvenc_gl::~nvenc_gl() {
    if (encoder) {
      destroy_encoder();
    }

    nvenc.reset();
    if (nvenc_library) {
      dlclose(nvenc_library);
    }
  }

  void nvenc_gl::set_input_texture(std::uint32_t texture, std::uint32_t target) {
    input_texture.texture = texture;
    input_texture.target = target;
  }

  bool nvenc_gl::wants_subframe_output() const {
    return true;
  }

  bool nvenc_gl::init_library() {
    if (!nvenc) {
      nvenc = load_nvenc_library(nvenc_library);
    }
    return nvenc != nullptr;
  }

  bool nvenc_gl::create_and_register_input_buffer() {
    if (!input_texture.texture) {
      BOOST_LOG(error) << "NvEnc: no OpenGL input texture set";
      return false;
    }

    if (!registered_input_buffer) {
      NV_ENC_REGISTER_RESOURCE register_resource = {.version = NV_ENC_REGISTER_RESOURCE_VER};
      register_resource.resourceType = NV_ENC_INPUT_RESOURCE_TYPE_OPENGL_TEX;
      register_resource.width = encoder_params.width;
      register_resource.height = encoder_params.height;
      register_resource.pitch = encoder_params.width;
      register_resource.resourceToRegister = &input_texture;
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

}  // namespace NVENC_NAMESPACE

namespace nvenc {

  std::unique_ptr<nvenc_gl_interface> create_nvenc_gl() {
    return std::make_unique<NVENC_NAMESPACE::nvenc_gl>();
  }

}  // namespace nvenc
#endif
