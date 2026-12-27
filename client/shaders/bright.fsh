#version 330
#extension GL_ARB_separate_shader_objects : require

uniform sampler2D InSampler;

layout(std140) uniform BrightConfig {
    float Start;
};

layout(location = 0) in vec2 texCoord;

layout(location = 0) out vec4 fragColor;

vec3 bright(vec2 at) {
    vec3 color = texture(InSampler, at).rgb;
    return color * smoothstep(Start, Start + 0.3, dot(color, vec3(0.3, 0.5, 0.2)));
}

// Keeps only what is bright. The result is much smaller than the screen, so look at four places for each pixel
void main() {
    vec2 step = 0.25 / vec2(320.0, 180.0);
    vec3 sum = bright(texCoord + step) + bright(texCoord - step)
        + bright(texCoord + vec2(step.x, -step.y)) + bright(texCoord + vec2(-step.x, step.y));
    fragColor = vec4(sum / 4.0, 1.0);
}
