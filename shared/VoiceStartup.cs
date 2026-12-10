namespace C3;

// The supervisor reads these stderr lines even when a native driver terminates the helper.
internal static class VoiceStartup
{
    internal const string BeginVulkan = "Starting Vulkan speech initialization.";
    internal const string EndVulkan = "Vulkan speech initialization step completed.";
}
