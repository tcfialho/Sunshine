/**
 * @file src/nvenc/nvenc_gl_interface.h
 * @brief Declarations for the SDK-neutral NVENC encoder fed from an OpenGL texture.
 */
#pragma once

#ifdef __linux__
  // standard includes
  #include <cstdint>
  #include <memory>

  // local includes
  #include "nvenc_encoder.h"

namespace nvenc {

  /**
   * @brief Standalone NVENC encoder that reads frames straight from an OpenGL texture.
   *
   * All encoder calls must happen on a thread where the OpenGL context owning the texture is current.
   */
  // Virtual inheritance is required because concrete encoders also inherit their SDK-specific implementation.
  class nvenc_gl_interface: public virtual nvenc_encoder {  // NOSONAR(cpp:S1011)
  public:
    ~nvenc_gl_interface() override = default;

    /**
     * @brief Set the texture to encode from; must be called before `create_encoder()`.
     *
     * @param texture OpenGL texture name; for NV12 a single-channel texture of width x (height * 3 / 2).
     * @param target OpenGL texture target, such as `GL_TEXTURE_2D`.
     */
    virtual void set_input_texture(std::uint32_t texture, std::uint32_t target) = 0;
  };

  /**
   * @brief Create an NVENC encoder that reads frames from an OpenGL texture.
   *
   * @return Encoder instance, or `nullptr` on failure.
   */
  std::unique_ptr<nvenc_gl_interface> create_nvenc_gl();

}  // namespace nvenc
#endif
