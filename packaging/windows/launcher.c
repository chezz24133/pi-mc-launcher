/* PiMC-Launcher.exe: runs launcher.py with the Python that is next to it. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <windows.h>
#include <shobjidl.h>

static int fail(PyStatus status)
{
    MessageBoxA(NULL, status.err_msg ? status.err_msg : "Python could not start.", "PiMC Launcher", MB_ICONERROR);
    return 1;
}

int wmain(int argc, wchar_t **argv)
{
    static wchar_t exe[32768], root[32768], script[32800];
    if (!GetModuleFileNameW(NULL, exe, 32768)) return 1;
    wcscpy(root, exe);
    for (int i = 0; i < 2; i++) { /* root\bin\PiMC-Launcher.exe */
        wchar_t *slash = wcsrchr(root, L'\\');
        if (!slash) return 1;
        *slash = 0;
    }
    swprintf(script, 32800, L"%ls\\share\\pimc-launcher\\launcher.py", root);
    _wputenv_s(L"PIMC_BUNDLE", root);
    _wputenv_s(L"MSYSTEM", L""); /* makes MSYS2's Python use / in paths */
    CreateMutexW(NULL, FALSE, L"PiMCLauncherRunning"); /* the installer waits until this is gone */
    SetCurrentProcessExplicitAppUserModelID(L"dev.local.PiMcLauncher");

    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    PyStatus status = Py_PreInitialize(&pre);
    if (PyStatus_Exception(status)) return fail(status);

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.parse_argv = 0;
    config.write_bytecode = 0;
    argv[0] = script;
    if (PyStatus_Exception(status = PyConfig_SetString(&config, &config.program_name, exe)) ||
        PyStatus_Exception(status = PyConfig_SetString(&config, &config.home, root)) ||
        PyStatus_Exception(status = PyConfig_SetString(&config, &config.run_filename, script)) ||
        PyStatus_Exception(status = PyConfig_SetArgv(&config, argc, argv)) ||
        PyStatus_Exception(status = Py_InitializeFromConfig(&config)))
        return fail(status);
    PyConfig_Clear(&config);
    return Py_RunMain();
}
