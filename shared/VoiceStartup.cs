namespace C3;

// The supervisor reads these stderr lines even when a native driver terminates the helper.
internal static class VoiceStartup
{
    internal const string BeginVulkan = "Starting Vulkan speech initialization.";
    internal const string EndVulkan = "Vulkan speech initialization step completed.";
    internal const string Ready = "Local speech helper ready.";
    internal const string VersionPrefix = "Running speech helper version ";
    internal const string BeginDecode = "Local speech decode started.";
    internal const string DecodeRecovered = "Local speech decode completed.";
    internal const string DecodeFailed = "Local speech decode failed.";
    internal const string CpuModel = "Local speech model ggml-base.en-q5_1.bin (Cpu).";
    internal const string VulkanModel = "Local speech model ggml-small.en-q5_1.bin (Vulkan).";
}
