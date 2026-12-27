#version 330
#extension GL_ARB_separate_shader_objects : require

uniform sampler2D InSampler;

layout(std140) uniform GlowBlurConfig {
    vec2 Step;
};

layout(location = 0) in vec2 texCoord;

layout(location = 0) out vec4 fragColor;

// A Gaussian blur over 9 pixels with 5 reads: a read between two pixels gives their average
void main() {
    vec2 pixels = Step / vec2(160.0, 90.0);
    vec2 near = pixels * 1.3846;
    vec2 far = pixels * 3.2308;
    vec3 sum = texture(InSampler, texCoord).rgb * 0.2270;
    sum += (texture(InSampler, texCoord + near).rgb + texture(InSampler, texCoord - near).rgb) * 0.3162;
    sum += (texture(InSampler, texCoord + far).rgb + texture(InSampler, texCoord - far).rgb) * 0.0703;
    fragColor = vec4(sum, 1.0);
}
