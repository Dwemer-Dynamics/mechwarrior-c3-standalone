using System.IO.Compression;
using System.Text.Json;

namespace C3.Lifecycle;

internal static class VoiceDiagnostics
{
    private static readonly string[] RuntimeLogs =
    [
        "lifecycle.log", "lifecycle.log.previous",
        "order-timing.jsonl", "order-timing.previous.jsonl",
        "move-jobs.jsonl", "move-jobs.previous.jsonl"
    ];
    private static readonly string[] TranscriptLogs = ["speech-intent.jsonl", "speech-intent.previous.jsonl"];

    internal static int Run(string saved, string[] args)
    {
        var mailbox = Path.Combine(saved, "C3Voice");
        var setting = Path.Combine(mailbox, VoiceInstallation.TranscriptSetting);
        try
        {
            switch (args)
            {
                case ["enable"]:
                    Directory.CreateDirectory(mailbox);
                    using (File.Open(setting, FileMode.OpenOrCreate, FileAccess.Write, FileShare.ReadWrite)) { }
                    return 0;
                case ["disable"]:
                    if (Directory.Exists(mailbox))
                        File.Delete(setting);
                    return 0;
                case ["collect", ..]:
                    var includeTranscripts = args.Length > 1 && args[1] == "--include-transcripts";
                    var outputArgs = args[(includeTranscripts ? 2 : 1)..];
                    if (outputArgs.Length > 1)
                        return 2;
                    var destination = outputArgs.Length == 1 ? outputArgs[0] :
                        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                    return Collect(saved, mailbox, destination, includeTranscripts);
                default:
                    return 2;
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return 1;
        }
    }

    private static int Collect(string saved, string mailbox, string destination, bool includeTranscripts)
    {
        if (!Directory.Exists(destination))
            return 1;
        var logs = RuntimeLogs.Select(name => Path.Combine(mailbox, name))
            .Append(Path.Combine(saved, "C3-bridge-started.txt"));
        if (includeTranscripts)
            logs = logs.Concat(TranscriptLogs.Select(name => Path.Combine(mailbox, name)));
        var archivePath = Path.Combine(destination, $"C3-Report-{DateTime.Now:yyyy-MM-dd_HH-mm-ss-fff}.zip");
        var created = false;
        try
        {
            using var stream = File.Open(archivePath, FileMode.CreateNew);
            created = true;
            using var archive = new ZipArchive(stream, ZipArchiveMode.Create);
            var exported = 0;
            var transcriptsIncluded = false;
            foreach (var path in logs.Where(File.Exists))
            {
                var name = Path.GetFileName(path);
                // A running session can rotate a log while the report is collecting it.
                FileStream input;
                try { input = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete); }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException) { continue; }
                using (input)
                using (var entry = archive.CreateEntry(name).Open())
                    input.CopyTo(entry);
                exported++;
                transcriptsIncluded |= TranscriptLogs.Contains(name);
            }
            using var receipt = archive.CreateEntry("diagnostics.txt").Open();
            using var writer = new StreamWriter(receipt);
            writer.WriteLine($"Collected UTC {DateTimeOffset.UtcNow:O}");
            writer.WriteLine($"C3 version {ReadVersion()}");
            writer.WriteLine($"Logs included: {exported}");
            writer.WriteLine($"Whisper transcripts included: {transcriptsIncluded}");
            return 0;
        }
        catch
        {
            if (created)
                File.Delete(archivePath);
            throw;
        }
    }

    private static string ReadVersion()
    {
        try
        {
            using var input = File.OpenRead(Path.Combine(AppContext.BaseDirectory, "..", "mod.json"));
            using var metadata = JsonDocument.Parse(input);
            return metadata.RootElement.ValueKind == JsonValueKind.Object &&
                metadata.RootElement.TryGetProperty("version", out var version) &&
                version.ValueKind == JsonValueKind.String ? version.GetString() ?? "unknown" : "unknown";
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException)
        {
            return "unknown";
        }
    }
}
