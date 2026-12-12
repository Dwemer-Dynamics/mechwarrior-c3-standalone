namespace C3.Lifecycle;

internal static class Program
{
    public static int Main(string[] args)
    {
        var localAppData = Environment.GetEnvironmentVariable("LOCALAPPDATA") ??
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (args is ["diagnostics", ..])
            return VoiceDiagnostics.Run(localAppData, args[1..]);
        if (args is not ["game-session"])
            return 2;

        try
        {
            var install = new VoiceInstallation(AppContext.BaseDirectory, localAppData);
            using var session = new Mutex(false, @"Local\MechWarriorC3.VoiceLifecycle");
            try
            {
                if (!session.WaitOne(0))
                    return 0;
            }
            catch (AbandonedMutexException)
            {
                // A previous host exited. Windows gave this process ownership.
            }
            try { new GameLifecycle(install).Run(); }
            finally { session.ReleaseMutex(); }
            return 0;
        }
        catch (Exception error)
        {
            // Diagnostics are shareable. Avoid exporting the player's filesystem paths.
            VoiceInstallation.LogFailure(localAppData, error is InvalidOperationException
                ? "Startup failed. Check the MW5Mercs\\Mods\\MechWarriorC3\\Speech installation path."
                : $"Startup failed ({error.GetType().Name}).");
            return 1;
        }
    }
}
