#version 450
// Full screen triangle; location 2 carries the clip position, as the lighting shader expects.
layout(location = 2) out vec4 clip;
void main()
{
    vec2 p = vec2((gl_VertexIndex << 1) & 2, gl_VertexIndex & 2) * 2.0 - 1.0;
    gl_Position = vec4(p, 0.0, 1.0);
    clip = vec4(p.x, -p.y, 0.0, 1.0);
}
