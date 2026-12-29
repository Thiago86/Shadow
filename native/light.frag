#version 450
#extension GL_EXT_samplerless_texture_functions : require
/*
 * The game's deferred light pass: adds up the point and spot lights of a pixel's 32x32 tile. It
 * stands in for the game's own shader (scripts/fix_light_shader.py), with two differences:
 *
 * - Every light ends inside the sphere the culling shader chose its tiles from. A light still
 *   bright at the edge of its tiles showed as flat coloured squares.
 * - All lights listed for the tile are used, not only those marked as within its depth range,
 *   which left square holes. Those that miss the pixel cost one or two reads and a comparison.
 *
 * It is the slowest pass of a frame, so it reads the lights as whole vectors, looks at the
 * surface only if there is a light for it, and has no more arithmetic than the result needs.
 * scripts/lighttest compares its picture with the game's.
 */
layout(set = 1, binding = 0, std140) uniform View { vec4 view[18]; };     // 0..3 to view space, 4..6 normals
layout(set = 1, binding = 8, std140) uniform Tiles { uvec4 tiles[63]; };  // 56: tile size, tiles in a row
layout(set = 1, binding = 91, std430) readonly buffer List { uint list[]; };        // which lights
layout(set = 1, binding = 92, std430) readonly buffer Heads { uint heads[]; };      // per tile: first, counts
layout(set = 1, binding = 93, std430) readonly buffer Points { vec4 points[]; };    // 13 for each light
layout(set = 1, binding = 94, std430) readonly buffer Spots { vec4 spots[]; };      // 12 for each light
layout(set = 1, binding = 32) uniform texture2D normals;
layout(set = 1, binding = 33) uniform texture2D depths;
layout(set = 1, binding = 35) uniform texture2D surfaces;
layout(set = 1, binding = 37) uniform texture2D reflections;
layout(set = 1, binding = 65) uniform texture2D occlusion;
layout(set = 1, binding = 24) uniform sampler smoothly;

layout(location = 2) in vec4 screen;
layout(location = 0) out vec4 diffuse;
layout(location = 1) out vec4 specular;

vec3 position, toPixel, normal;         // in view space
float gloss, soft, softShare, wrap, facing;
vec3 diffuseSum = vec3(0.0), specularSum = vec3(0.0);
bool surfaceKnown = false;

void readSurface(ivec2 pixel)
{
    surfaceKnown = true;
    vec3 n = normalize(texelFetch(normals, pixel, 0).xyz * 2.0 - 1.0);
    normal = vec3(dot(n, view[4].xyz), dot(n, view[5].xyz), dot(n, view[6].xyz));
    vec2 surface = texelFetch(surfaces, pixel, 0).xy;
    gloss = exp2(surface.x * 13.0);
    soft = surface.y * 10.0;
    softShare = soft / (soft + 1.0);
    float towards = dot(-toPixel, normal);
    facing = clamp(towards, 0.0, 1.0);
    wrap = max(towards + 1.0, 0.0) * 0.5;
    wrap *= wrap;
}

bool isNumber(vec3 v)
{
    return (floatBitsToUint(v.x + v.y + v.z) & 0x7f800000u) != 0x7f800000u;
}

/* window: how much of the light gets here; through: strength and sharpness from behind */
void add(vec3 light, float distance, float window, vec4 colour, vec3 shine, vec2 through)
{
    float towards = dot(normal, light);
    float reach = distance * colour.w;
    float near = 1.4 / (reach + 1.4);
    float near2 = near * near;
    float far = 1.0 - near2;
    float round = soft * far * far;
    float amount = max(far * towards + near2 + round, 0.0) * window
                 / ((round * 2.0 + 1.0) * (reach * reach * 0.7 + 1.0));
    float back = clamp(dot(light, toPixel), 0.0, 1.0);
    back = exp2(log2(max(back, 1e-37)) * through.y * 32.0) * wrap * through.x;
    vec3 sum = colour.xyz * (amount * (1.0 + back * softShare));

    float wide = reach * reach * 10.0 + 10.0;
    float rough = 1.0 - 0.95 * sqrt(min(log2(max(gloss * wide / (wide + gloss), 1.0)) * (1.0 / 13.0), 1.0));
    rough *= rough;
    float rough2 = rough * rough;
    float lit = clamp(towards, 0.0, 1.0);
    float half_ = clamp(dot(normal, normalize(light - toPixel)), 0.0, 1.0);
    float peak = half_ * half_ * (rough2 - 1.0) + 1.0;
    float shade = max(max(facing, lit), 0.0001) * (1.0 - rough * 0.5) + rough * 0.5;
    float shining = window * lit * rough2 * 25.0 / (peak * peak * 3.1415901 * shade * wide);

    // a light that is not a number adds nothing, instead of making the pixel black
    if (isNumber(sum)) diffuseSum += sum;
    vec3 bright = shine * shining;
    if (isNumber(bright)) specularSum += bright;
}

/* 1 inside the light's outline on screen, 0 beyond it, even if the pixel's depth is wrong */
float outline(vec3 centre, float radius2, float sharpness)
{
    float along = max(dot(centre, toPixel), 0.0);
    return clamp(sharpness * (1.0 - max(dot(centre, centre) - along * along, 0.0) / radius2), 0.0, 1.0);
}

void main()
{
    diffuse = specular = vec4(0.0, 0.0, 0.0, 1.0);
    ivec2 pixel = ivec2(gl_FragCoord.xy);
    uvec2 tile = uvec2(pixel) / max(tiles[56].x, 1u);
    uint head = (tile.y * tiles[56].y + tile.x) * 3u;
    uint counts = heads[head + 1u];
    if (counts == 0u) discard;
    uint at = heads[head], pointsEnd = at + (counts & 65535u), spotsEnd = pointsEnd + (counts >> 16);

    vec4 clip = vec4(screen.xy, texelFetch(depths, pixel, 0).x, 1.0);
    position = vec3(dot(clip, view[0]), dot(clip, view[1]), dot(clip, view[2])) / dot(clip, view[3]);
    toPixel = position * inversesqrt(max(dot(position, position), 1e-30));

    for (; at < pointsEnd; at++) {
        uint light = (list[at] & 65535u) * 13u;
        vec4 place = points[light];                             // w: 1 / reach^2
        vec4 more = points[light + 3u];                         // through, -, radius
        vec3 away = place.xyz - position;
        float distance2 = dot(away, away), radius2 = more.w * more.w;
        float window = clamp(1.0 - distance2 * place.w, 0.0, 1.0);
        if (radius2 > 0.0) {
            if (distance2 >= radius2) continue;
            window = min(window, 1.0 - distance2 / radius2) * outline(place.xyz, radius2, 4.0);
        }
        if (window <= 0.0) continue;
        if (!surfaceKnown) readSurface(pixel);
        float distance = sqrt(distance2);
        add(away / max(distance, 1e-15), distance, window, points[light + 1u], points[light + 2u].xyz, more.xy);
    }
    vec4 here = vec4(position, 1.0);
    for (; at < spotsEnd; at++) {
        uint light = (list[at] & 65535u) * 12u;
        vec4 sphere = spots[light + 9u];
        float radius2 = sphere.w * sphere.w, window = 1.0;
        if (radius2 > 0.0) window = outline(sphere.xyz, radius2, 8.0);
        if (window <= 0.0 || !(dot(here, spots[light + 6u]) > 0.0)) continue;
        vec2 cone = vec2(dot(here, spots[light + 4u]), dot(here, spots[light + 5u])) / dot(here, spots[light + 7u]);
        window *= max(1.0 - dot(cone, cone), 0.0);
        if (window <= 0.0) continue;
        vec4 place = spots[light];                              // w: reach
        vec3 away = place.xyz - position;
        float distance2 = dot(away, away);
        window *= max(1.0 - distance2 / (place.w * place.w), 0.0);
        if (window <= 0.0) continue;
        if (!surfaceKnown) readSurface(pixel);
        float distance = sqrt(distance2);
        add(away / max(distance, 1e-15), distance, window, spots[light + 1u], spots[light + 2u].xyz, spots[light + 3u].xy);
    }
    if (!surfaceKnown) return;
    float strength = textureLod(sampler2D(occlusion, smoothly), screen.xy * vec2(0.5, -0.5) + 0.5, 0.0).x
                   * uintBitsToFloat(tiles[62].z);
    vec3 reflection = texelFetch(reflections, pixel, 0).xyz;
    diffuse.xyz = diffuseSum * strength;
    specular.xyz = specularSum * reflection * reflection * strength;
}
