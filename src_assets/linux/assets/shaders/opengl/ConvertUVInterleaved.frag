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
//--------------------------------------------------------------------------------------
void main() {
  float x = gl_FragCoord.x - origin_x;
  float chroma_column = floor(x * 0.5);

  // Same sampling as ConvertUV.frag, centered on this chroma column
  float u_right = (2.0 * chroma_column + 1.0) * width_i;
  float u_left = u_right - width_i;
  vec3 rgb_left  = texture(image, vec2(u_left, uuv.z)).rgb;
  vec3 rgb_right = texture(image, vec2(u_right, uuv.z)).rgb;
  vec3 rgb       = (rgb_left + rgb_right) * 0.5;

  float u = dot(color_vec_u.xyz, rgb) + color_vec_u.w;
  float v = dot(color_vec_v.xyz, rgb) + color_vec_v.w;

  u = u * range_uv.x + range_uv.y;
  v = v * range_uv.x + range_uv.y;

  color = mod(floor(x), 2.0) < 0.5 ? u : v;
}
