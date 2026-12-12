using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;

namespace C3.Lifecycle;

internal sealed class VoiceInstallation
{
    internal const string ModName = "MechWarriorC3";
    private static readonly object LogLock = new();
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
        Pak = Path.Combine(mod!.FullName, "Paks", "MechWarriorC3.pak");
        Metadata = Path.Combine(mod.FullName, "mod.json");
        _modList = Path.Combine(mods!.FullName, "modlist.json");
    }

    public string Game { get; }
    public string Helper { get; }
    public string BaseModel { get; }
    public string VulkanModel { get; }
    public string Mailbox { get; }
    public string Pak { get; }
    public string Metadata { get; }
    public string? MissingComponent() =>
        !File.Exists(Pak) ? "MechWarriorC3.pak" :
        !File.Exists(Metadata) ? "mod.json" :
        !File.Exists(Helper) ? "C3.Speech.exe" :
        !File.Exists(Path.ChangeExtension(Helper, ".dll")) ? "C3.Speech.dll" :
        !File.Exists(BaseModel) && !File.Exists(VulkanModel) ? "both speech models" : null;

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
            if (!mods.TryGetProperty(ModName, out var mod) || mod.ValueKind != JsonValueKind.Object ||
                !mod.TryGetProperty("bEnabled", out var enabled) ||
                enabled.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
                return null;
            return enabled.GetBoolean();
        }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
        catch (JsonException) { return null; }
    }

    public void Log(string message) => WriteLog(Mailbox, message);

    public static void LogFailure(string localAppData, string message) =>
        WriteLog(Path.Combine(SavedDirectory(localAppData), "C3Voice"), message);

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
    private const int PollMilliseconds = 500;
    private const int ModListGraceMilliseconds = 6000;
    private const int StartupTimeoutMilliseconds = 30000;
    private const int DecodeTimeoutMilliseconds = 12000;
    private bool _busy;

    public void Run()
    {
        using var current = Process.GetCurrentProcess();
        using var game = FindGame(current.SessionId);
        if (game is null)
        {
            install.Log("Startup skipped. No matching MW5 process at this installation.");
            return;
        }
        install.Log($"Session host {typeof(GameLifecycle).Assembly.GetName().Version} for MW5 process {game.Id}.");
        if (!File.Exists(install.VulkanModel))
            install.Log("Missing Small (Vulkan) speech model.");
        if (!File.Exists(install.BaseModel))
            install.Log("Missing Base (CPU) speech model.");
        try { RunGame(game); }
        finally { install.Log("Voice session ended."); }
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
        Listener? listener = null;
        long? unreadableSince = null;
        var cpuOnly = false;
        var restarted = false;
        try
        {
            while (!game.HasExited)
            {
                if (install.MissingComponent() is { } missing)
                {
                    install.Log($"Startup failed. Missing {missing}.");
                    return;
                }
                var enabled = install.Enabled();
                if (enabled == false)
                {
                    install.Log("C3 is disabled in modlist.json.");
                    return;
                }
                if (enabled is null)
                {
                    if (unreadableSince is null)
                    {
                        install.Log("Waiting for enabled status in modlist.json.");
                        unreadableSince = Environment.TickCount64;
                    }
                    if (Environment.TickCount64 - unreadableSince >= ModListGraceMilliseconds)
                    {
                        install.Log("Startup stopped. Enabled status unavailable in modlist.json after 6 s.");
                        return;
                    }
                }
                else if (unreadableSince is not null)
                {
                    install.Log("C3 enabled status recovered.");
                    unreadableSince = null;
                }

                if (listener is not null && Failure(listener) is { } failure)
                {
                    install.Log(failure);
                    var failed = listener;
                    listener = null;
                    if (!StopVoice(failed.Process, watchdog: true))
                        return;
                    // The stderr reader has drained. A failed native initialization may have emitted
                    // only BeginVulkan. A crash after readiness gets one same-backend restart.
                    var vulkan = !cpuOnly && failed.Vulkan;
                    if (failed.Ready && failed.DecodeFailures < 2 && !failed.DecodeHung &&
                        !restarted && !cpuOnly)
                    {
                        restarted = true;
                        cpuOnly = !vulkan;
                        install.Log("Restarting the voice helper after an unexpected exit.");
                    }
                    else if (vulkan && File.Exists(install.BaseModel))
                    {
                        cpuOnly = true;
                        install.Log(failed.Ready
                            ? "Vulkan speech decoding failed. Retrying on CPU for this game session."
                            : "Vulkan speech startup failed. Retrying on CPU for this game session.");
                    }
                    else
                    {
                        install.Log("Voice recovery stopped. Check the installed models and restart MW5.");
                        return;
                    }
                }
                if (listener is null && enabled == true && !game.HasExited)
                {
                    try { listener = StartVoice(game.Id, cpuOnly); }
                    catch (Exception error) when (error is Win32Exception or IOException or UnauthorizedAccessException)
                    {
                        install.Log($"Could not start the voice helper ({error.GetType().Name}).");
                        return;
                    }
                }
                game.WaitForExit(PollMilliseconds);
            }
        }
        finally
        {
            if (listener is not null)
                StopVoice(listener.Process);
        }
    }

    private static string? Failure(Listener listener)
    {
        var voice = listener.Process;
        if (voice.HasExited)
        {
            voice.WaitForExit(); // Drain the redirected initialization and decode markers.
            return $"Voice helper exited ({voice.ExitCode}).";
        }
        if (!listener.Ready && listener.Elapsed.ElapsedMilliseconds >= StartupTimeoutMilliseconds)
            return $"Voice helper startup timed out after {listener.Elapsed.ElapsedMilliseconds} ms.";
        if (listener.DecodeHung)
            return "Voice helper decode timed out.";
        if (listener.DecodeFailures >= 2)
            return "Two consecutive speech decodes failed.";
        return null;
    }

    // The native backend can hang or terminate the helper before managed exception handling runs.
    // Scope each callback and its progress flags to one process so stale markers cannot affect a retry.
    private sealed class Listener(Process process, VoiceInstallation installation)
    {
        public Process Process { get; } = process;
        public Stopwatch Elapsed { get; } = Stopwatch.StartNew();
        public volatile bool Ready;
        public volatile bool Vulkan;
        public volatile int DecodeFailures;
        private long _decodingSince;
        public bool DecodeHung
        {
            get
            {
                var start = Interlocked.Read(ref _decodingSince);
                return start > 0 && Environment.TickCount64 - start >= DecodeTimeoutMilliseconds;
            }
        }

        public void Observe(object sender, DataReceivedEventArgs entry)
        {
            var line = entry.Data;
            switch (line)
            {
                case null: return;
                case VoiceStartup.BeginVulkan:
                case VoiceStartup.VulkanModel:
                    Vulkan = true;
                    break;
                case VoiceStartup.CpuModel:
                    Vulkan = false;
                    break;
                case VoiceStartup.EndVulkan:
                    break;
                case VoiceStartup.Ready:
                    Ready = true;
                    installation.Log($"Voice helper startup completed in {Elapsed.ElapsedMilliseconds} ms.");
                    break;
                case VoiceStartup.BeginDecode:
                    Interlocked.Exchange(ref _decodingSince, Environment.TickCount64);
                    return;
                case VoiceStartup.DecodeRecovered:
                    Interlocked.Exchange(ref _decodingSince, 0);
                    DecodeFailures = 0;
                    return;
                case VoiceStartup.DecodeFailed:
                    Interlocked.Exchange(ref _decodingSince, 0);
                    DecodeFailures++;
                    break;
                default:
                    // Keep runtime exception paths, native driver chatter and optional text out of reports.
                    if (line.StartsWith(VoiceStartup.VersionPrefix, StringComparison.Ordinal) &&
                        Version.TryParse(line[VoiceStartup.VersionPrefix.Length..], out _))
                        break;
                    if (line.StartsWith("{\"activity\":\"speech_order\",", StringComparison.Ordinal))
                        break;
                    if (line.StartsWith("Microphone unavailable", StringComparison.Ordinal) ||
                        line.StartsWith("Discarded interrupted recording", StringComparison.Ordinal))
                        installation.Log("Microphone unavailable or interrupted.");
                    else if (line.StartsWith("Could not publish speech reply", StringComparison.Ordinal))
                        installation.Log("Could not publish speech reply.");
                    return;
            }
            installation.Log(line);
        }
    }

    private Listener? StartVoice(int gameId, bool cpuOnly)
    {
        Directory.CreateDirectory(install.Mailbox);
        try
        {
            // A manual listener owns this same exclusive lock. Never close another process.
            using var owned = File.Open(Path.Combine(install.Mailbox, "helper.lock"),
                FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        }
        catch (IOException error) when ((error.HResult & 0xffff) is 32 or 33)
        {
            if (!_busy)
                install.Log("Another listener owns helper.lock. Close any manual C3 voice helper.");
            _busy = true;
            return null;
        }
        if (_busy)
            install.Log("Listener lock released.");
        _busy = false;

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

        var voice = new Process { StartInfo = start };
        var listener = new Listener(voice, install);
        voice.ErrorDataReceived += listener.Observe;
        try
        {
            if (!voice.Start())
                throw new IOException("Windows did not create a voice helper process.");
            install.Log($"Started voice helper {voice.Id} for MW5 process {gameId}.");
            voice.BeginErrorReadLine();
            return listener;
        }
        catch
        {
            // Disposing the started process closes the session pipe if startup was interrupted.
            voice.Dispose();
            throw;
        }
    }

    private bool StopVoice(Process voice, bool watchdog = false)
    {
        using (voice)
        {
            try { voice.StandardInput.Close(); }
            catch (IOException) { }
            if (!voice.WaitForExit(watchdog ? 1000 : 6000))
            {
                try { voice.Kill(); }
                catch (InvalidOperationException) when (voice.HasExited) { }
                if (!voice.WaitForExit(2000))
                {
                    install.Log("The owned voice helper did not stop. Skipping any retry.");
                    return false;
                }
            }
            voice.WaitForExit();
            install.Log($"Voice helper {voice.Id} stopped ({voice.ExitCode}).");
            return true;
        }
    }
}
