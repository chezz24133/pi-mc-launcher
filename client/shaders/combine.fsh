#version 330
#extension GL_ARB_separate_shader_objects : require

uniform sampler2D InSampler;

uniform sampler2D NearSampler;
uniform sampler2D FarSampler;

layout(std140) uniform GlowConfig {
    float Strength;
};

layout(location = 0) in vec2 texCoord;

layout(location = 0) out vec4 fragColor;

// Adds a small and a wide glow. Less where everything around is bright: a lamp at night should glow, the day sky
// should not turn white
void main() {
    vec4 color = texture(InSampler, texCoord);
    vec3 near = texture(NearSampler, texCoord).rgb;
    vec3 far = texture(FarSampler, texCoord).rgb;
    float room = 1.0 - dot(far, vec3(0.3, 0.5, 0.2));
    vec3 glow = 0.6 * (1.0 - exp(-(near * 0.4 + far) * Strength * room * room * room * room / 0.6));
    fragColor = vec4(1.0 - (1.0 - color.rgb) * (1.0 - glow), color.a);
}
