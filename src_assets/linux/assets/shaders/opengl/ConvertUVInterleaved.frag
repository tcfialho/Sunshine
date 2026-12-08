#version 300 es

#ifdef GL_ES
// Pixel coordinates are used to pick U or V, which needs more than lowp precision
precision highp float;
#endif

uniform sampler2D image;
uniform float width_i;
uniform float origin_x;

layout(shared) uniform ColorMatrix {
  vec4 color_vec_y;
  vec4 color_vec_u;
  vec4 color_vec_v;
  vec2 range_y;
  vec2 range_uv;
};

in vec3 uuv;
layout(location = 0) out float color;

//--------------------------------------------------------------------------------------
// Pixel Shader
//
// Writes the chroma plane of an NV12 frame into a single-channel texture, the way NVENC
// reads it: one byte per pixel with U on even columns and V on odd columns.
// Uses a single hardware-bilinear texture fetch midway between the pair's two luma texels
// and computes only the channel (U or V) needed for this pixel.
//--------------------------------------------------------------------------------------
void main() {
  float x = gl_FragCoord.x - origin_x;
  int xi = int(x);

  float u_mid = (float(xi & ~1) + 0.5) * width_i;
  vec3 rgb = texture(image, vec2(u_mid, uuv.z)).rgb;

  vec4 cv = ((xi & 1) == 0) ? color_vec_u : color_vec_v;
  color = (dot(cv.xyz, rgb) + cv.w) * range_uv.x + range_uv.y;
}
