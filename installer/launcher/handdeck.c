/* HandDeck.exe: starts HandDeck with the Python beside it (py\python3xx.dll), under HandDeck's own name and icon.
 *
 * It does exactly what Python's own pythonw.exe does: it hands its command line to Python's Py_Main. HandDeck runs
 * as before; Windows only shows "HandDeck" instead of "Python" (the firewall question, the sound mixer, startup
 * apps, notifications). Built from this file by the setup's GitHub workflow (installer/launcher/build_launcher.py).
 * Part of HandDeck, GPL-3.0. An unofficial Star Citizen fan tool.
 */
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <wchar.h>

typedef int (__cdecl *PyMainFn)(int argc, wchar_t **argv);

static void fail(const wchar_t *what)
{
    wchar_t msg[700];
    _snwprintf_s(msg, 700, _TRUNCATE, L"HandDeck could not start: %s.\n\nInstalling HandDeck again fixes this "
                 L"(shogy-hr.com/handdeck).", what);
    MessageBoxW(NULL, msg, L"HandDeck", MB_OK | MB_ICONERROR);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    wchar_t dir[MAX_PATH], pattern[MAX_PATH], dll[MAX_PATH];
    WIN32_FIND_DATAW fd;
    HANDLE find;
    HMODULE py = NULL;
    PyMainFn py_main;
    wchar_t **argv;
    wchar_t *slash;
    int argc = 0, rc;
    DWORD n;

    (void)inst; (void)prev; (void)cmd; (void)show;
    n = GetModuleFileNameW(NULL, dir, MAX_PATH);
    if (n == 0 || n >= MAX_PATH || (slash = wcsrchr(dir, L'\\')) == NULL) {
        fail(L"its own folder was not found");
        return 1;
    }
    *slash = 0;
    /* python3XX.dll beside this file (not python3.dll, the small one that only points to it) */
    _snwprintf_s(pattern, MAX_PATH, _TRUNCATE, L"%s\\python3*.dll", dir);
    find = FindFirstFileW(pattern, &fd);
    if (find != INVALID_HANDLE_VALUE) {
        do {
            if (_wcsicmp(fd.cFileName, L"python3.dll") != 0) {
                _snwprintf_s(dll, MAX_PATH, _TRUNCATE, L"%s\\%s", dir, fd.cFileName);
                py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
                break;
            }
        } while (FindNextFileW(find, &fd));
        FindClose(find);
    }
    if (py == NULL) {
        fail(L"Python (py\\python3xx.dll) was not found");
        return 1;
    }
    py_main = (PyMainFn)GetProcAddress(py, "Py_Main");
    if (py_main == NULL) {
        fail(L"Python's Py_Main was not found");
        return 1;
    }
    argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (argv == NULL) {
        fail(L"its command line could not be read");
        return 1;
    }
    rc = py_main(argc, argv);
    LocalFree(argv);
    return rc;
}
