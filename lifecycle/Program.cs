namespace C3.Lifecycle;

internal static class Program
{
    public static int Main(string[] args)
    {
        if (args is not ["game-session"])
            return 2;

        try
        {
            var localAppData = Environment.GetEnvironmentVariable("LOCALAPPDATA") ??
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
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
            VoiceInstallation.LogFailure(error.Message);
            return 1;
        }
    }
}
