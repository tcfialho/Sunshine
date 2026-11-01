/**
 * @file src/nvenc/nvenc_gl.h
 * @brief Declarations for the Linux NVENC encoder fed from an OpenGL texture.
 */
#pragma once

#ifdef __linux__
  // local includes
  #include "nvenc_base.h"
  #include "nvenc_gl_interface.h"

namespace NVENC_NAMESPACE {

  /**
   * @brief NVENC encoder in OpenGL mode, reading the converted frame straight from its texture.
   *
   * Avoids mapping the texture into CUDA and copying it into a separate input surface every frame.
   */
  class nvenc_gl final: public nvenc_base, public ::nvenc::nvenc_gl_interface {
  public:
    nvenc_gl();

    ~nvenc_gl() override;

    void set_input_texture(std::uint32_t texture, std::uint32_t target) override;

  protected:
    bool init_library() override;

    bool create_and_register_input_buffer() override;

    bool wants_subframe_output() const override;

  private:
    void *nvenc_library = nullptr;  ///< `libnvidia-encode.so.1` handle.
    NV_ENC_INPUT_RESOURCE_OPENGL_TEX input_texture {};  ///< Texture registered as the encoder input.
  };

}  // namespace NVENC_NAMESPACE
#endif
