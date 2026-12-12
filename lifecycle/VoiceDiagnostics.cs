using System.ComponentModel;
using System.Diagnostics;
using System.IO.Compression;

namespace C3.Lifecycle;

internal static class VoiceDiagnostics
{
    private static readonly string[] RuntimeLogs =
    [
        "lifecycle.log.previous", "lifecycle.log",
        "order-timing.previous.jsonl", "order-timing.jsonl",
        "move-jobs.previous.jsonl", "move-jobs.jsonl"
    ];
    private static readonly string[] TranscriptLogs = ["speech-intent.jsonl", "speech-intent.previous.jsonl"];

    internal static int Run(string localAppData, string[] args)
    {
        var saved = VoiceInstallation.SavedDirectory(localAppData);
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
                    var show = args is ["collect", "--show"];
                    var outputArgs = args[(includeTranscripts || show ? 2 : 1)..];
                    if (outputArgs.Length > 1)
                        return 2;
                    var destination = outputArgs.Length == 1 ? outputArgs[0] :
                        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                    if (!Directory.Exists(destination))
                        return 1;
                    var archive = Collect(localAppData, saved, mailbox, destination, includeTranscripts);
                    if (show)
                        ShowArchive(archive);
                    return 0;
                default:
                    return 2;
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return 1;
        }
    }

    private static string Collect(string localAppData, string saved, string mailbox, string destination,
        bool includeTranscripts)
    {
        var report = new VoiceReport();
        var logs = RuntimeLogs.Select(name => Path.Combine(mailbox, name))
            .Append(Path.Combine(saved, "C3-bridge-started.txt"))
            .Append(Path.Combine(saved, "C3-voice-launch.txt"));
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
                {
                    if (TranscriptLogs.Contains(name))
                        input.CopyTo(entry);
                    else
                    {
                        report.RecordFile(name, File.GetLastWriteTimeUtc(input.SafeFileHandle));
                        using var reader = new StreamReader(input);
                        using var output = new StreamWriter(entry);
                        while (reader.ReadLine() is { } line)
                        {
                            // Older helpers occasionally logged exception paths. Never include
                            // those paths or a stray intent trace in the ordinary shareable logs.
                            if (line.Contains(":\\", StringComparison.Ordinal) ||
                                line.Contains("\"transcript\"", StringComparison.OrdinalIgnoreCase) ||
                                line.Contains("intent_observation", StringComparison.OrdinalIgnoreCase))
                                continue;
                            output.WriteLine(line);
                            report.Read(name, line);
                        }
                    }
                }
                exported++;
                transcriptsIncluded |= TranscriptLogs.Contains(name);
            }
            using var receipt = archive.CreateEntry("diagnostics.txt").Open();
            using var writer = new StreamWriter(receipt);
            writer.WriteLine($"Collected UTC {DateTimeOffset.UtcNow:O}");
            writer.WriteLine($"Logs included: {exported}");
            writer.WriteLine($"Whisper transcripts included: {transcriptsIncluded}");
            InstallationReport.Write(writer, localAppData, report);
            report.Write(writer);
            return archivePath;
        }
        catch
        {
            if (created)
                File.Delete(archivePath);
            throw;
        }
    }

    private static void ShowArchive(string path)
    {
        try
        {
            var explorer = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe");
            using var window = Process.Start(new ProcessStartInfo(explorer, $"/select,\"{path}\"") { UseShellExecute = false });
        }
        catch (Exception error) when (error is Win32Exception or InvalidOperationException)
        {
            // The ZIP was saved successfully even when the shell cannot open the Desktop.
        }
    }
}
