"""A real Windows console for a test to run a program in, and the screen a person would see in it.

A program started in a ConPTY pseudo-console sees a console: isatty() is true and the window's width is the one asked
for. The console hands back a redrawn screen as a stream of escape sequences, not the bytes the program wrote, so
screen_text() replays that stream onto a grid the way a terminal window does.
"""
import ctypes
import subprocess
import threading
from ctypes import wintypes

PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
STARTF_USESTDHANDLES = 0x00000100
INVALID_HANDLE_VALUE = -1
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
WAIT_TIMEOUT_MS = 120_000
# The window is far taller than any report, so nothing scrolls off the top.
WINDOW_ROWS = 300
CURSOR_REPORT_REQUEST, CURSOR_REPORT = "\x1b[6n", "\x1b[1;1R"


def screen_text(raw, columns):
    """The text a window `columns` wide shows after `raw` is written to it: rows with trailing blanks cut, the empty
    rows below the last text dropped, every row ended by a newline."""
    rows = [[" "] * columns]
    row = col = 0
    pending_wrap = False

    def at(r):
        while len(rows) <= r:
            rows.append([" "] * columns)
        return rows[r]

    i = 0
    while i < len(raw):
        ch = raw[i]
        i += 1
        if ch == "\x1b":
            kind = raw[i] if i < len(raw) else ""
            i += 1
            if kind == "[":
                start = i
                while i < len(raw) and not "@" <= raw[i] <= "~":
                    i += 1
                params, final = raw[start:i], raw[i] if i < len(raw) else ""
                i += 1
                numbers = [int(p) if p.isdigit() else 0 for p in params.lstrip("?>=").split(";")]
                first = numbers[0] or 1
                if params[:1] in ("?", ">", "="):
                    continue
                if final in "Hf":
                    row, col = first - 1, (numbers[1] if len(numbers) > 1 and numbers[1] else 1) - 1
                elif final == "A":
                    row = max(0, row - first)
                elif final == "B":
                    row += first
                elif final == "C":
                    col = min(columns - 1, col + first)
                elif final == "D":
                    col = max(0, col - first)
                elif final == "G":
                    col = min(columns - 1, first - 1)
                elif final == "d":
                    row = first - 1
                elif final == "K":
                    line = at(row)
                    mode = numbers[0]
                    cut = range(col, columns) if mode == 0 else range(col + 1) if mode == 1 else range(columns)
                    for c in cut:
                        line[c] = " "
                elif final == "J":
                    mode = numbers[0]
                    if mode == 0:
                        line = at(row)
                        for c in range(col, columns):
                            line[c] = " "
                        for r in range(row + 1, len(rows)):
                            rows[r] = [" "] * columns
                    else:
                        rows[:] = [[" "] * columns]
                elif final == "X":
                    line = at(row)
                    for c in range(col, min(columns, col + first)):
                        line[c] = " "
                if final in "HfABCDGdKJX":  # color and mode codes leave a pending wrap standing
                    pending_wrap = False
            elif kind == "]":
                while i < len(raw) and raw[i] != "\x07" and raw[i:i + 2] != "\x1b\\":
                    i += 1
                i += 1 if raw[i:i + 1] == "\x07" else 2
            elif kind in "()":
                i += 1
        elif ch == "\r":
            col, pending_wrap = 0, False
        elif ch == "\n":
            row += 1
            pending_wrap = False
        elif ch == "\b":
            col, pending_wrap = max(0, col - 1), False
        elif ch >= " ":
            if pending_wrap:
                row, col, pending_wrap = row + 1, 0, False
            at(row)[col] = ch
            if col == columns - 1:
                pending_wrap = True
            else:
                col += 1
    lines = ["".join(line).rstrip() for line in rows]
    while lines and not lines[-1]:
        lines.pop()
    return "".join(line + "\n" for line in lines)


def run_in_console(argv, cwd, env, columns):
    """Run argv in a pseudo-console `columns` wide; return (what its window shows, exit status). Windows only."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _declare(kernel32)
    in_read, in_write = wintypes.HANDLE(), wintypes.HANDLE()
    out_read, out_write = wintypes.HANDLE(), wintypes.HANDLE()
    _check(kernel32.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), None, 0))
    _check(kernel32.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), None, 0))
    console = wintypes.HANDLE()
    _check(kernel32.CreatePseudoConsole(_Coord(columns, WINDOW_ROWS), in_read, out_write, 0, ctypes.byref(console)) == 0)
    # The console holds its own copies of the pipe ends it uses.
    kernel32.CloseHandle(in_read)
    kernel32.CloseHandle(out_write)

    size = ctypes.c_size_t()
    kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attributes = ctypes.create_string_buffer(size.value)
    _check(kernel32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)))
    _check(kernel32.UpdateProcThreadAttribute(attributes, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, console,
                                              ctypes.sizeof(wintypes.HANDLE), None, None))
    startup = _StartupInfoEx()
    startup.info.cb = ctypes.sizeof(_StartupInfoEx)
    # Without these the child keeps this process's redirected standard handles and writes past the console.
    startup.info.flags = STARTF_USESTDHANDLES
    startup.info.std_in = startup.info.std_out = startup.info.std_err = INVALID_HANDLE_VALUE
    startup.attributes = ctypes.cast(attributes, ctypes.c_void_p)
    process = _ProcessInformation()
    block = ctypes.create_unicode_buffer("".join("%s=%s\0" % item for item in sorted(env.items())) + "\0")
    _check(kernel32.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(argv)), None, None, False,  # baseline:allow-test-process: only a started program has a console to write to
                                   EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT, block, str(cwd),
                                   ctypes.byref(startup), ctypes.byref(process)))
    chunks = []
    reader = threading.Thread(target=_drain, args=(kernel32, out_read, in_write, chunks), daemon=True)
    reader.start()
    waited = kernel32.WaitForSingleObject(process.process, WAIT_TIMEOUT_MS)
    if waited != 0:
        kernel32.TerminateProcess(process.process, 1)
    status = wintypes.DWORD()
    kernel32.GetExitCodeProcess(process.process, ctypes.byref(status))
    # Closing the console flushes its last screen; the reader ends when the pipe does.
    kernel32.ClosePseudoConsole(console)
    reader.join(timeout=30)
    for handle in (process.process, process.thread, in_write, out_read):
        kernel32.CloseHandle(handle)
    kernel32.DeleteProcThreadAttributeList(attributes)
    if waited != 0:
        raise TimeoutError("the program did not finish in %d seconds" % (WAIT_TIMEOUT_MS // 1000))
    raw = b"".join(chunks).decode("utf-8", errors="replace")
    shown = screen_text(raw, columns)
    if not shown:
        raise AssertionError("the console showed nothing (exit %d); it wrote %d characters: %r" % (status.value, len(raw), raw[:800]))
    return shown, status.value


def _drain(kernel32, out_read, in_write, chunks):
    buffer = ctypes.create_string_buffer(65536)
    count = wintypes.DWORD()
    while kernel32.ReadFile(out_read, buffer, len(buffer), ctypes.byref(count), None) and count.value:
        data = buffer.raw[:count.value]
        chunks.append(data)
        # A console may ask where the cursor is and hold its output until the window answers.
        if CURSOR_REPORT_REQUEST.encode() in data:
            kernel32.WriteFile(in_write, CURSOR_REPORT.encode(), len(CURSOR_REPORT), ctypes.byref(count), None)


def _check(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())


class _Coord(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR),
                ("title", wintypes.LPWSTR), ("x", wintypes.DWORD), ("y", wintypes.DWORD),
                ("x_size", wintypes.DWORD), ("y_size", wintypes.DWORD), ("x_chars", wintypes.DWORD),
                ("y_chars", wintypes.DWORD), ("fill", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("show", wintypes.WORD), ("reserved2_size", wintypes.WORD), ("reserved2", ctypes.c_void_p),
                ("std_in", wintypes.HANDLE), ("std_out", wintypes.HANDLE), ("std_err", wintypes.HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("info", _StartupInfo), ("attributes", ctypes.c_void_p)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE), ("process_id", wintypes.DWORD),
                ("thread_id", wintypes.DWORD)]


def _declare(kernel32):
    """Name each call's types: ctypes would pass a 64-bit handle as a 32-bit int."""
    handle, pointer = wintypes.HANDLE, ctypes.c_void_p
    kernel32.CreatePipe.argtypes = [ctypes.POINTER(handle), ctypes.POINTER(handle), pointer, wintypes.DWORD]
    kernel32.CreatePseudoConsole.argtypes = [_Coord, handle, handle, wintypes.DWORD, ctypes.POINTER(handle)]
    kernel32.CreatePseudoConsole.restype = ctypes.c_long
    kernel32.ClosePseudoConsole.argtypes = [handle]
    kernel32.ClosePseudoConsole.restype = None
    kernel32.InitializeProcThreadAttributeList.argtypes = [pointer, wintypes.DWORD, wintypes.DWORD,
                                                           ctypes.POINTER(ctypes.c_size_t)]
    kernel32.UpdateProcThreadAttribute.argtypes = [pointer, wintypes.DWORD, ctypes.c_size_t, handle, ctypes.c_size_t,
                                                   pointer, pointer]
    kernel32.DeleteProcThreadAttributeList.argtypes = [pointer]
    kernel32.DeleteProcThreadAttributeList.restype = None
    kernel32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, pointer, pointer, wintypes.BOOL,
                                        wintypes.DWORD, pointer, wintypes.LPCWSTR, pointer, pointer]
    kernel32.ReadFile.argtypes = [handle, pointer, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), pointer]
    kernel32.WriteFile.argtypes = [handle, pointer, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), pointer]
    kernel32.WaitForSingleObject.argtypes = [handle, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [handle, ctypes.POINTER(wintypes.DWORD)]
    kernel32.TerminateProcess.argtypes = [handle, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [handle]
