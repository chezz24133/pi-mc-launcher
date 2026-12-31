#version 330
#extension GL_ARB_separate_shader_objects : require

uniform sampler2D Sampler0;

layout(location = 0) in vec2 texCoord0;
layout(location = 1) in vec4 vertexColor;

layout(location = 0) out vec4 fragColor;

// The sky and its clouds have no picture: their place in it is below zero. Opacity is only for the haze and for water,
// so that leaves far away don't get a bright edge
void main() {
    vec4 picture = texture(Sampler0, max(texCoord0, vec2(0.0)));
    if (texCoord0.x < 0.0) {
        picture = vec4(1.0);
    }
    if (picture.a < 0.3) {
        discard;
    }
    fragColor = vec4(picture.rgb * vertexColor.rgb, vertexColor.a);
}
