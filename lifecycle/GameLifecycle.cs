using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;

namespace C3.Lifecycle;

internal sealed class VoiceInstallation
{
    internal const string ModName = "MechWarriorC3";
    private static readonly object LogLock = new();
    private readonly string _pak;
    private readonly string _metadata;
    private readonly string _modList;

    public VoiceInstallation(string speechDirectory, string localAppData)
    {
        var speech = new DirectoryInfo(speechDirectory);
        var mod = speech.Parent;
        var mods = mod?.Parent;
        var mw5 = mods?.Parent;
        if (mw5 is null || !NameIs(speech, "Speech") || !NameIs(mod, ModName) ||
            !NameIs(mods, "Mods") || !NameIs(mw5, "MW5Mercs"))
            throw new InvalidOperationException("Copy the MechWarriorC3 folder into MW5Mercs\\Mods before enabling automatic voice.");

        Game = Path.Combine(mw5.FullName, "Binaries", "Win64", "MechWarrior-Win64-Shipping.exe");
        Helper = Path.Combine(speech.FullName, "C3.Speech.exe");
        BaseModel = Path.Combine(speech.FullName, "Models", "ggml-base.en-q5_1.bin");
        VulkanModel = Path.Combine(speech.FullName, "Models", "ggml-small.en-q5_1.bin");
        Mailbox = Path.Combine(SavedDirectory(localAppData), "C3Voice");
        _pak = Path.Combine(mod!.FullName, "Paks", "MechWarriorC3.pak");
        _metadata = Path.Combine(mod.FullName, "mod.json");
        _modList = Path.Combine(mods!.FullName, "modlist.json");
    }

    public string Game { get; }
    public string Helper { get; }
    public string BaseModel { get; }
    public string VulkanModel { get; }
    public string Mailbox { get; }
    public bool Present => File.Exists(_pak) && File.Exists(_metadata) && File.Exists(Helper);

    internal static string SavedDirectory(string localAppData) => Path.Combine(localAppData, "MW5Mercs", "Saved");

    internal const string TranscriptSetting = "trace-intent.enabled";

    public bool? Enabled()
    {
        try
        {
            using var file = File.Open(_modList, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            using var json = JsonDocument.Parse(file);
            if (json.RootElement.ValueKind != JsonValueKind.Object ||
                !json.RootElement.TryGetProperty("modStatus", out var mods) || mods.ValueKind != JsonValueKind.Object)
                return null;
            return mods.TryGetProperty(ModName, out var mod) && mod.ValueKind == JsonValueKind.Object &&
                mod.TryGetProperty("bEnabled", out var enabled) && enabled.ValueKind == JsonValueKind.True;
        }
        catch (FileNotFoundException) { return false; }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
        catch (JsonException) { return null; }
    }

    public void Log(string message) => WriteLog(Mailbox, message);

    public static void LogFailure(string message) => WriteLog(
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "MW5Mercs", "Saved", "C3Voice"), message);

    private static void WriteLog(string directory, string message)
    {
        lock (LogLock)
        {
            try
            {
                Directory.CreateDirectory(directory);
                var log = new FileInfo(Path.Combine(directory, "lifecycle.log"));
                if (log.Exists && log.Length >= 512 * 1024)
                    File.Move(log.FullName, log.FullName + ".previous", overwrite: true);
                File.AppendAllText(log.FullName, $"{DateTimeOffset.Now:O} {message}{Environment.NewLine}");
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }

    private static bool NameIs(DirectoryInfo? directory, string name) =>
        string.Equals(directory?.Name, name, StringComparison.OrdinalIgnoreCase);
}

internal sealed class GameLifecycle(VoiceInstallation install)
{
    private const int PollMilliseconds = 750;
    private volatile bool _initializingVulkan;

    public void Run()
    {
        using var current = Process.GetCurrentProcess();
        using var game = FindGame(current.SessionId);
        if (game is not null && install.Present && install.Enabled() == true)
            RunGame(game);
    }

    private Process? FindGame(int sessionId)
    {
        Process? match = null;
        foreach (var process in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(install.Game)))
        {
            try
            {
                if (match is null && process.SessionId == sessionId &&
                    string.Equals(process.MainModule?.FileName, install.Game, StringComparison.OrdinalIgnoreCase))
                {
                    match = process;
                    continue;
                }
            }
            catch (Win32Exception) { }
            catch (InvalidOperationException) { }
            process.Dispose();
        }
        return match;
    }

    private void RunGame(Process game)
    {
        Process? voice = null;
        long retryAfter = 0;
        var cpuOnly = false;
        try
        {
            while (!game.HasExited && install.Present && install.Enabled() != false)
            {
                if (voice is { HasExited: true })
                {
                    // Drain redirected stderr before inspecting the last initialization marker.
                    voice.WaitForExit();
                    install.Log($"Voice helper exited ({voice.ExitCode}).");
                    if (!cpuOnly && voice.ExitCode != 0 && _initializingVulkan)
                    {
                        cpuOnly = true;
                        retryAfter = 0;
                        install.Log("Vulkan speech startup failed. Retrying on CPU for this game session.");
                    }
                    voice.Dispose();
                    voice = null;
                }
                if (voice is null && Environment.TickCount64 >= retryAfter && install.Enabled() == true)
                {
                    retryAfter = Environment.TickCount64 + 10000;
                    try { voice = StartVoice(game.Id, cpuOnly); }
                    catch (Exception error) when (error is Win32Exception or IOException or UnauthorizedAccessException)
                    {
                        install.Log($"Could not start the voice helper. {error.Message}");
                    }
                }
                game.WaitForExit(PollMilliseconds);
            }
        }
        finally
        {
            if (voice is not null)
                StopVoice(voice);
        }
    }

    private Process? StartVoice(int gameId, bool cpuOnly)
    {
        Directory.CreateDirectory(install.Mailbox);
        try
        {
            // The real listener takes this same exclusive lock. Leave an existing manual listener alone.
            using var owned = File.Open(Path.Combine(install.Mailbox, "helper.lock"),
                FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        }
        catch (IOException) { return null; }

        var start = new ProcessStartInfo(install.Helper)
        {
            WorkingDirectory = Path.GetDirectoryName(install.Helper)!,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardError = true
        };
        foreach (var argument in new[] { "--listen", install.BaseModel, install.Mailbox, "--vulkan-model", install.VulkanModel })
            start.ArgumentList.Add(argument);
        if (File.Exists(Path.Combine(install.Mailbox, VoiceInstallation.TranscriptSetting)))
        {
            start.ArgumentList.Add("--trace-intent");
            install.Log("Local transcript diagnostics enabled.");
        }
        if (cpuOnly)
            start.ArgumentList.Add("--cpu");
        start.ArgumentList.Add("--managed-session");

        _initializingVulkan = false;
        var voice = new Process { StartInfo = start };
        voice.ErrorDataReceived += (_, entry) =>
        {
            if (entry.Data == VoiceStartup.BeginVulkan)
                _initializingVulkan = true;
            else if (entry.Data == VoiceStartup.EndVulkan)
                _initializingVulkan = false;
            if (entry.Data is not null)
                install.Log(entry.Data);
        };
        try
        {
            if (!voice.Start())
                throw new IOException("Windows did not create a voice helper process.");
            voice.BeginErrorReadLine();
            install.Log($"Started voice helper {voice.Id} for MW5 process {gameId}.");
            return voice;
        }
        catch
        {
            // Disposing the started process closes the session pipe if startup was interrupted.
            voice.Dispose();
            throw;
        }
    }

    private void StopVoice(Process voice)
    {
        using (voice)
        {
            try { voice.StandardInput.Close(); }
            catch (IOException) { }
            if (!voice.WaitForExit(6000))
            {
                try { voice.Kill(); }
                catch (InvalidOperationException) when (voice.HasExited) { }
                voice.WaitForExit(2000);
            }
            if (voice.HasExited)
                install.Log($"Voice helper {voice.Id} stopped ({voice.ExitCode}).");
        }
    }
}
