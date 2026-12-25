// Runs the game's tile culling compute shader and its tiled lighting pixel shader on a CPU
// Vulkan driver (lavapipe), on made-up lights and geometry, so a shader change can be checked
// without a phone.
//
//   harness <inputs dir> <cull.spv> <light.spv> <fullscreen vert.spv>
//
// Reads *.bin from the inputs dir (see scene.py) and writes out0.bin / out1.bin there.
#include <vulkan/vulkan.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <algorithm>

#define CHECK(x) do { VkResult vr_ = (x); if (vr_ != VK_SUCCESS) { \
    fprintf(stderr, "%s:%d: VkResult %d\n", __FILE__, __LINE__, vr_); exit(1); } } while (0)

static const uint32_t W = 1560, H = 720;
static VkPhysicalDevice phys;
static VkDevice dev;

static std::vector<char> load(const std::string &path) {
    FILE *f = fopen(path.c_str(), "rb");
    if (!f) { fprintf(stderr, "cannot read %s\n", path.c_str()); exit(1); }
    fseek(f, 0, SEEK_END);
    std::vector<char> d(ftell(f));
    fseek(f, 0, SEEK_SET);
    if (fread(d.data(), 1, d.size(), f) != d.size()) exit(1);
    fclose(f);
    return d;
}

static uint32_t memoryType(uint32_t bits) {
    VkPhysicalDeviceMemoryProperties p;
    vkGetPhysicalDeviceMemoryProperties(phys, &p);
    const VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    for (uint32_t i = 0; i < p.memoryTypeCount; i++)
        if ((bits & (1u << i)) && (p.memoryTypes[i].propertyFlags & want) == want) return i;
    exit(2);
}

struct Buffer { VkBuffer b; VkDeviceMemory m; void *p; size_t size; };

static Buffer buffer(size_t size, const void *data) {
    Buffer r{};
    r.size = size;
    VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    ci.size = size;
    ci.usage = VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT | VK_BUFFER_USAGE_STORAGE_BUFFER_BIT |
               VK_BUFFER_USAGE_TRANSFER_SRC_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    CHECK(vkCreateBuffer(dev, &ci, nullptr, &r.b));
    VkMemoryRequirements q;
    vkGetBufferMemoryRequirements(dev, r.b, &q);
    VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = q.size;
    ai.memoryTypeIndex = memoryType(q.memoryTypeBits);
    CHECK(vkAllocateMemory(dev, &ai, nullptr, &r.m));
    CHECK(vkBindBufferMemory(dev, r.b, r.m, 0));
    CHECK(vkMapMemory(dev, r.m, 0, VK_WHOLE_SIZE, 0, &r.p));
    if (data) memcpy(r.p, data, size); else memset(r.p, 0, size);
    return r;
}

struct Image { VkImage i; VkImageView v; };

static Image image(VkFormat format, VkImageUsageFlags usage) {
    Image r{};
    VkImageCreateInfo ci{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
    ci.imageType = VK_IMAGE_TYPE_2D;
    ci.format = format;
    ci.extent = {W, H, 1};
    ci.mipLevels = ci.arrayLayers = 1;
    ci.samples = VK_SAMPLE_COUNT_1_BIT;
    ci.usage = usage;
    CHECK(vkCreateImage(dev, &ci, nullptr, &r.i));
    VkMemoryRequirements q;
    vkGetImageMemoryRequirements(dev, r.i, &q);
    VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    ai.allocationSize = q.size;
    VkPhysicalDeviceMemoryProperties p;
    vkGetPhysicalDeviceMemoryProperties(phys, &p);
    for (uint32_t i = 0; i < p.memoryTypeCount; i++)
        if (q.memoryTypeBits & (1u << i)) { ai.memoryTypeIndex = i; break; }
    VkDeviceMemory m;
    CHECK(vkAllocateMemory(dev, &ai, nullptr, &m));
    CHECK(vkBindImageMemory(dev, r.i, m, 0));
    VkImageViewCreateInfo vi{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
    vi.image = r.i;
    vi.viewType = VK_IMAGE_VIEW_TYPE_2D;
    vi.format = format;
    vi.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
    CHECK(vkCreateImageView(dev, &vi, nullptr, &r.v));
    return r;
}

static VkShaderModule module(const std::string &path) {
    auto code = load(path);
    VkShaderModuleCreateInfo ci{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
    ci.codeSize = code.size();
    ci.pCode = reinterpret_cast<const uint32_t *>(code.data());
    VkShaderModule m;
    CHECK(vkCreateShaderModule(dev, &ci, nullptr, &m));
    return m;
}

struct Binding { uint32_t n; VkDescriptorType type; const Buffer *buf; const Image *img; VkSampler sampler; };

static VkDescriptorSetLayout layoutOf(const std::vector<Binding> &b) {
    std::vector<VkDescriptorSetLayoutBinding> l;
    for (auto &x : b) l.push_back({x.n, x.type, 1, VK_SHADER_STAGE_ALL, nullptr});
    VkDescriptorSetLayoutCreateInfo ci{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    ci.bindingCount = l.size();
    ci.pBindings = l.data();
    VkDescriptorSetLayout r;
    CHECK(vkCreateDescriptorSetLayout(dev, &ci, nullptr, &r));
    return r;
}

static VkDescriptorSet setOf(VkDescriptorPool pool, VkDescriptorSetLayout layout, const std::vector<Binding> &b) {
    VkDescriptorSetAllocateInfo ai{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    ai.descriptorPool = pool;
    ai.descriptorSetCount = 1;
    ai.pSetLayouts = &layout;
    VkDescriptorSet s;
    CHECK(vkAllocateDescriptorSets(dev, &ai, &s));
    for (auto &x : b) {
        VkDescriptorBufferInfo bi{x.buf ? x.buf->b : VK_NULL_HANDLE, 0, VK_WHOLE_SIZE};
        VkDescriptorImageInfo ii{x.sampler, x.img ? x.img->v : VK_NULL_HANDLE, VK_IMAGE_LAYOUT_GENERAL};
        VkWriteDescriptorSet w{VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        w.dstSet = s;
        w.dstBinding = x.n;
        w.descriptorCount = 1;
        w.descriptorType = x.type;
        w.pBufferInfo = &bi;
        w.pImageInfo = &ii;
        vkUpdateDescriptorSets(dev, 1, &w, 0, nullptr);
    }
    return s;
}

int main(int argc, char **argv) {
    if (argc != 5) { fprintf(stderr, "usage: harness dir cull.spv light.spv quad.vert.spv\n"); return 1; }
    const std::string dir = std::string(argv[1]) + "/";

    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.apiVersion = VK_API_VERSION_1_2;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    VkInstance inst;
    CHECK(vkCreateInstance(&ici, nullptr, &inst));
    uint32_t n = 8;
    VkPhysicalDevice all[8];
    vkEnumeratePhysicalDevices(inst, &n, all);
    phys = all[0];
    for (uint32_t i = 0; i < n; i++) {
        VkPhysicalDeviceProperties p;
        vkGetPhysicalDeviceProperties(all[i], &p);
        if (p.deviceType == VK_PHYSICAL_DEVICE_TYPE_CPU) phys = all[i];
    }
    float priority = 1;
    VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueCount = 1;
    qci.pQueuePriorities = &priority;
    VkPhysicalDeviceFeatures features{};
    features.fragmentStoresAndAtomics = VK_TRUE;
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1;
    dci.pQueueCreateInfos = &qci;
    dci.pEnabledFeatures = &features;
    CHECK(vkCreateDevice(phys, &dci, nullptr, &dev));
    VkQueue queue;
    vkGetDeviceQueue(dev, 0, 0, &queue);

    auto file = [&](const char *name) { auto d = load(dir + name); return buffer(d.size(), d.data()); };
    Buffer csCb = file("cs_cb0.bin"), psCb0 = file("ps_cb0.bin"), psCb8 = file("ps_cb8.bin");
    Buffer points = file("points.bin"), spots = file("spots.bin");
    Buffer list = buffer(4u << 22, nullptr), header = buffer(4u << 16, nullptr), counter = buffer(256, nullptr);

    const VkImageUsageFlags texUse = VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    const char *texName[6] = {"t_normal.bin", "t_depth.bin", "t_rough.bin", "t_albedo.bin", "t_ao.bin", "t_depth_cs.bin"};
    Image tex[6];
    Buffer staging[6];
    for (int i = 0; i < 6; i++) {
        tex[i] = image(VK_FORMAT_R32G32B32A32_SFLOAT, texUse);
        staging[i] = file(texName[i]);
    }
    const VkImageUsageFlags rtUse = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
    Image rt0 = image(VK_FORMAT_R32G32B32A32_SFLOAT, rtUse), rt1 = image(VK_FORMAT_R32G32B32A32_SFLOAT, rtUse);
    Buffer out0 = buffer(W * H * 16, nullptr), out1 = buffer(W * H * 16, nullptr);

    VkSamplerCreateInfo sci{VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO};
    sci.addressModeU = sci.addressModeV = sci.addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;
    VkSampler sampler;
    CHECK(vkCreateSampler(dev, &sci, nullptr, &sampler));

    const auto UB = VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER;
    const auto SB = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
    const auto TX = VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE;
    std::vector<Binding> cs = {
        {0, UB, &csCb, nullptr, 0}, {51, SB, &points, nullptr, 0}, {52, SB, &spots, nullptr, 0},
        {160, SB, &list, nullptr, 0}, {161, SB, &header, nullptr, 0}, {162, SB, &counter, nullptr, 0},
        {33, TX, nullptr, &tex[5], 0}};
    std::vector<Binding> ps = {
        {0, UB, &psCb0, nullptr, 0}, {8, UB, &psCb8, nullptr, 0},
        {91, SB, &list, nullptr, 0}, {92, SB, &header, nullptr, 0}, {93, SB, &points, nullptr, 0},
        {94, SB, &spots, nullptr, 0}, {24, VK_DESCRIPTOR_TYPE_SAMPLER, nullptr, nullptr, sampler},
        {32, TX, nullptr, &tex[0], 0}, {33, TX, nullptr, &tex[1], 0}, {35, TX, nullptr, &tex[2], 0},
        {37, TX, nullptr, &tex[3], 0}, {65, TX, nullptr, &tex[4], 0}};

    VkDescriptorPoolSize sizes[] = {{UB, 16}, {SB, 32}, {TX, 32}, {VK_DESCRIPTOR_TYPE_SAMPLER, 4}};
    VkDescriptorPoolCreateInfo pci{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    pci.maxSets = 4;
    pci.poolSizeCount = 4;
    pci.pPoolSizes = sizes;
    VkDescriptorPool pool;
    CHECK(vkCreateDescriptorPool(dev, &pci, nullptr, &pool));

    VkDescriptorSetLayout csLayout = layoutOf(cs), psLayout = layoutOf(ps), empty = layoutOf({});
    VkDescriptorSet csSet = setOf(pool, csLayout, cs), psSet = setOf(pool, psLayout, ps);

    VkPipelineLayoutCreateInfo lci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    lci.setLayoutCount = 1;
    lci.pSetLayouts = &csLayout;
    VkPipelineLayout csPipeLayout, psPipeLayout;
    CHECK(vkCreatePipelineLayout(dev, &lci, nullptr, &csPipeLayout));
    VkDescriptorSetLayout both[2] = {empty, psLayout};
    lci.setLayoutCount = 2;
    lci.pSetLayouts = both;
    CHECK(vkCreatePipelineLayout(dev, &lci, nullptr, &psPipeLayout));

    VkComputePipelineCreateInfo cpi{VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
    cpi.stage = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, nullptr, 0,
                 VK_SHADER_STAGE_COMPUTE_BIT, module(argv[2]), "main", nullptr};
    cpi.layout = csPipeLayout;
    VkPipeline compute;
    CHECK(vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpi, nullptr, &compute));

    VkAttachmentDescription att[2]{};
    for (auto &a : att) {
        a.format = VK_FORMAT_R32G32B32A32_SFLOAT;
        a.samples = VK_SAMPLE_COUNT_1_BIT;
        a.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;
        a.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
        a.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        a.finalLayout = VK_IMAGE_LAYOUT_GENERAL;
    }
    VkAttachmentReference refs[2] = {{0, VK_IMAGE_LAYOUT_GENERAL}, {1, VK_IMAGE_LAYOUT_GENERAL}};
    VkSubpassDescription sub{};
    sub.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS;
    sub.colorAttachmentCount = 2;
    sub.pColorAttachments = refs;
    VkRenderPassCreateInfo rpci{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO};
    rpci.attachmentCount = 2;
    rpci.pAttachments = att;
    rpci.subpassCount = 1;
    rpci.pSubpasses = &sub;
    VkRenderPass pass;
    CHECK(vkCreateRenderPass(dev, &rpci, nullptr, &pass));
    VkImageView views[2] = {rt0.v, rt1.v};
    VkFramebufferCreateInfo fci{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO};
    fci.renderPass = pass;
    fci.attachmentCount = 2;
    fci.pAttachments = views;
    fci.width = W;
    fci.height = H;
    fci.layers = 1;
    VkFramebuffer fb;
    CHECK(vkCreateFramebuffer(dev, &fci, nullptr, &fb));

    VkPipelineShaderStageCreateInfo stages[2] = {
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, nullptr, 0, VK_SHADER_STAGE_VERTEX_BIT,
         module(argv[4]), "main", nullptr},
        {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, nullptr, 0, VK_SHADER_STAGE_FRAGMENT_BIT,
         module(argv[3]), "main", nullptr}};
    VkPipelineVertexInputStateCreateInfo vin{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo ia{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO};
    ia.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
    VkViewport vp{0, 0, (float)W, (float)H, 0, 1};
    VkRect2D sc{{0, 0}, {W, H}};
    VkPipelineViewportStateCreateInfo vps{VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO};
    vps.viewportCount = 1;
    vps.pViewports = &vp;
    vps.scissorCount = 1;
    vps.pScissors = &sc;
    VkPipelineRasterizationStateCreateInfo rs{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO};
    rs.lineWidth = 1;
    VkPipelineMultisampleStateCreateInfo ms{VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO};
    ms.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;
    VkPipelineColorBlendAttachmentState blend[2]{};
    blend[0].colorWriteMask = blend[1].colorWriteMask = 15;
    VkPipelineColorBlendStateCreateInfo cb{VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO};
    cb.attachmentCount = 2;
    cb.pAttachments = blend;
    VkGraphicsPipelineCreateInfo gpi{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO};
    gpi.stageCount = 2;
    gpi.pStages = stages;
    gpi.pVertexInputState = &vin;
    gpi.pInputAssemblyState = &ia;
    gpi.pViewportState = &vps;
    gpi.pRasterizationState = &rs;
    gpi.pMultisampleState = &ms;
    gpi.pColorBlendState = &cb;
    gpi.layout = psPipeLayout;
    gpi.renderPass = pass;
    VkPipeline graphics;
    CHECK(vkCreateGraphicsPipelines(dev, VK_NULL_HANDLE, 1, &gpi, nullptr, &graphics));

    VkCommandPoolCreateInfo cpci{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    VkCommandPool cpool;
    CHECK(vkCreateCommandPool(dev, &cpci, nullptr, &cpool));
    VkCommandBufferAllocateInfo cai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cai.commandPool = cpool;
    cai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cai.commandBufferCount = 1;
    VkCommandBuffer c;
    CHECK(vkAllocateCommandBuffers(dev, &cai, &c));
    VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    CHECK(vkBeginCommandBuffer(c, &begin));
    VkQueryPoolCreateInfo qpci{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO, nullptr, 0, VK_QUERY_TYPE_TIMESTAMP, 2};
    VkQueryPool stamps;
    CHECK(vkCreateQueryPool(dev, &qpci, nullptr, &stamps));
    vkCmdResetQueryPool(c, stamps, 0, 2);

    auto barrier = [&]() {
        VkMemoryBarrier mb{VK_STRUCTURE_TYPE_MEMORY_BARRIER, nullptr, VK_ACCESS_MEMORY_WRITE_BIT,
                           VK_ACCESS_MEMORY_READ_BIT | VK_ACCESS_MEMORY_WRITE_BIT};
        vkCmdPipelineBarrier(c, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                             0, 1, &mb, 0, nullptr, 0, nullptr);
    };
    for (int i = 0; i < 6; i++) {
        VkImageMemoryBarrier ib{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
        ib.oldLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        ib.newLayout = VK_IMAGE_LAYOUT_GENERAL;
        ib.dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        ib.image = tex[i].i;
        ib.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        vkCmdPipelineBarrier(c, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
                             0, 0, nullptr, 0, nullptr, 1, &ib);
        VkBufferImageCopy copy{};
        copy.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
        copy.imageExtent = {W, H, 1};
        vkCmdCopyBufferToImage(c, staging[i].b, tex[i].i, VK_IMAGE_LAYOUT_GENERAL, 1, &copy);
    }
    barrier();
    vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_COMPUTE, compute);
    vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_COMPUTE, csPipeLayout, 0, 1, &csSet, 0, nullptr);
    vkCmdDispatch(c, (W + 31) / 32, (H + 31) / 32, 1);
    barrier();
    VkClearValue clear[2]{};
    VkRenderPassBeginInfo rbi{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO};
    rbi.renderPass = pass;
    rbi.framebuffer = fb;
    rbi.renderArea = sc;
    rbi.clearValueCount = 2;
    rbi.pClearValues = clear;
    vkCmdWriteTimestamp(c, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, stamps, 0);
    vkCmdBeginRenderPass(c, &rbi, VK_SUBPASS_CONTENTS_INLINE);
    vkCmdBindPipeline(c, VK_PIPELINE_BIND_POINT_GRAPHICS, graphics);
    vkCmdBindDescriptorSets(c, VK_PIPELINE_BIND_POINT_GRAPHICS, psPipeLayout, 1, 1, &psSet, 0, nullptr);
    vkCmdDraw(c, 3, 1, 0, 0);
    vkCmdEndRenderPass(c);
    vkCmdWriteTimestamp(c, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, stamps, 1);
    barrier();
    VkBufferImageCopy copy{};
    copy.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
    copy.imageExtent = {W, H, 1};
    vkCmdCopyImageToBuffer(c, rt0.i, VK_IMAGE_LAYOUT_GENERAL, out0.b, 1, &copy);
    vkCmdCopyImageToBuffer(c, rt1.i, VK_IMAGE_LAYOUT_GENERAL, out1.b, 1, &copy);
    barrier();
    CHECK(vkEndCommandBuffer(c));
    VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};
    si.commandBufferCount = 1;
    si.pCommandBuffers = &c;
    CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE));
    CHECK(vkQueueWaitIdle(queue));
    if (const char *n = getenv("REPEAT")) {
        // Best of n runs of the lighting draw alone, to compare the cost of two shader versions.
        VkPhysicalDeviceProperties props;
        vkGetPhysicalDeviceProperties(phys, &props);
        double best = 1e30;
        for (int i = 0; i < atoi(n); i++) {
            CHECK(vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE));
            CHECK(vkQueueWaitIdle(queue));
            uint64_t t[2];
            CHECK(vkGetQueryPoolResults(dev, stamps, 0, 2, sizeof t, t, 8, VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WAIT_BIT));
            best = std::min(best, (t[1] - t[0]) * props.limits.timestampPeriod * 1e-6);
        }
        printf("lighting draw, best of %s: %.1f ms\n", n, best);
    }
    for (int i = 0; i < 2; i++) {
        FILE *f = fopen((dir + (i ? "out1.bin" : "out0.bin")).c_str(), "wb");
        fwrite((i ? out1 : out0).p, 1, W * H * 16, f);
        fclose(f);
    }
    printf("listed entries: %u\n", *static_cast<uint32_t *>(counter.p));
    return 0;
}
