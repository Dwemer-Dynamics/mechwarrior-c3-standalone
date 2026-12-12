using System.ComponentModel;
using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;

namespace C3.Lifecycle;

internal static class InstallationReport
{
    private static readonly string[] Components =
    [
        "mod.json", "Paks/MechWarriorC3.pak",
        "Speech/C3.Lifecycle.exe", "Speech/C3.Lifecycle.dll",
        "Speech/C3.Speech.exe", "Speech/C3.Speech.dll", "Speech/Whisper.net.dll",
        "Speech/Models/ggml-small.en-q5_1.bin", "Speech/Models/ggml-base.en-q5_1.bin",
        "Speech/runtimes/win-x64/whisper.dll", "Speech/runtimes/vulkan/win-x64/whisper.dll",
        "Speech/runtimes/vulkan/win-x64/ggml-vulkan-whisper.dll"
    ];

    // Identify a second installation or a manually launched helper without exporting personal paths.
    internal static void Write(TextWriter writer, string localAppData, VoiceReport report)
    {
        var mod = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, ".."));
        writer.WriteLine($"C3 version {ReadVersion(mod)}");
        writer.WriteLine($"Report tool version {typeof(InstallationReport).Assembly.GetName().Version}");
        var games = Running("MechWarrior-Win64-Shipping").Select(process => new FileInfo(process.Path).Directory)
            .Where(folder => folder?.Name.Equals("Win64", StringComparison.OrdinalIgnoreCase) == true &&
                folder.Parent?.Name.Equals("Binaries", StringComparison.OrdinalIgnoreCase) == true &&
                folder.Parent.Parent?.Name.Equals("MW5Mercs", StringComparison.OrdinalIgnoreCase) == true)
            .Select(folder => Path.Combine(folder!.Parent!.Parent!.FullName, "Mods", VoiceInstallation.ModName))
            .Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
        Describe(writer, mod, localAppData, "Report copy");
        if (games.Length == 0)
            writer.WriteLine("No running MW5 installation could be verified.");
        foreach (var current in games)
        {
            if (current.Equals(mod, StringComparison.OrdinalIgnoreCase))
                writer.WriteLine("Running MW5 uses this Mods folder.");
            else
            {
                writer.WriteLine("WARNING: Running MW5 uses a different Mods folder.");
                Describe(writer, current, localAppData, "Running game's mod");
            }
        }
        var helpers = Running("C3.Speech");
        if (helpers.Count == 0)
            writer.WriteLine("No running C3 speech helper could be verified.");
        foreach (var helper in helpers)
        {
            var same = helper.Path.Equals(Path.Combine(mod, "Speech", "C3.Speech.exe"), StringComparison.OrdinalIgnoreCase);
            var matched = games.Any(root => helper.Path.Equals(Path.Combine(root, "Speech", "C3.Speech.exe"),
                StringComparison.OrdinalIgnoreCase));
            var location = same ? "report copy" : matched ? "running game's mod" : "another folder";
            var dll = Path.ChangeExtension(helper.Path, ".dll");
            writer.WriteLine($"Running helper {helper.Id} ({location}), version {ReadAssembly(dll)}, " +
                $"backend {report.CurrentBackend(helper.Id, helper.Started)}, DLL SHA-256 {Hash(dll)}");
            if (games.Length > 0 && !matched)
                writer.WriteLine("WARNING: The running helper is outside the running game's mod.");
        }
    }

    private static void Describe(TextWriter writer, string mod, string localAppData, string label)
    {
        var speech = Path.Combine(mod, "Speech");
        var dll = Path.Combine(speech, "C3.Speech.dll");
        writer.WriteLine($"{label} version {ReadVersion(mod)}, speech {ReadAssembly(dll)}");
        writer.WriteLine($"Pak SHA-256 {Hash(Path.Combine(mod, "Paks", "MechWarriorC3.pak"))}");
        writer.WriteLine($"Speech DLL SHA-256 {Hash(dll)}");
        try
        {
            var installation = new VoiceInstallation(speech, localAppData);
            writer.WriteLine($"MW5Mercs/Mods/MechWarriorC3 enabled: {installation.Enabled()?.ToString() ?? "unknown"}");
        }
        catch (InvalidOperationException)
        {
            writer.WriteLine("Outside MW5Mercs/Mods/MechWarriorC3. Installed status unknown.");
        }
        var missing = Components.Where(component => !File.Exists(Path.Combine(mod, component))).ToArray();
        writer.WriteLine($"Missing components: {(missing.Length == 0 ? "none detected" : string.Join(", ", missing))}");
    }

    private static List<(int Id, string Path, DateTimeOffset Started)> Running(string name)
    {
        using var current = Process.GetCurrentProcess();
        var matches = new List<(int, string, DateTimeOffset)>();
        foreach (var process in Process.GetProcessesByName(name))
        {
            using (process)
            {
                try
                {
                    if (process.SessionId == current.SessionId && process.MainModule?.FileName is { } path)
                        matches.Add((process.Id, path, process.StartTime));
                }
                catch (Exception error) when (error is Win32Exception or InvalidOperationException or UnauthorizedAccessException) { }
            }
        }
        return matches;
    }

    private static string ReadVersion(string mod)
    {
        try
        {
            using var input = File.OpenRead(Path.Combine(mod, "mod.json"));
            using var metadata = JsonDocument.Parse(input);
            if (metadata.RootElement.ValueKind == JsonValueKind.Object &&
                metadata.RootElement.TryGetProperty("version", out var version) &&
                version.ValueKind == JsonValueKind.String &&
                Version.TryParse(version.GetString(), out var value))
                return value.ToString();
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException) { }
        return "unknown";
    }

    private static string ReadAssembly(string path)
    {
        try { return AssemblyName.GetAssemblyName(path).Version?.ToString() ?? "unknown"; }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or BadImageFormatException)
        {
            return "unavailable";
        }
    }

    private static string Hash(string path)
    {
        try
        {
            using var input = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            return Convert.ToHexStringLower(SHA256.HashData(input));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            return "unavailable";
        }
    }
}
