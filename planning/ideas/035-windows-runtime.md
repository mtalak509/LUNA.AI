# 035. Make the Windows host shell stop, return clean output, and pass its tests

- id: 035
- status: shaped
- source: own
- value: high

## Why

LUNA 0.4.3 was run on Windows Server 2022 with Python 3.11.9, a source
checkout, OpenRouter and `openai/gpt-6.2-sol`. Setup, the connection probe
and the ordinary CLI path worked: help, a plain answer, file read, write,
edit and search, Plan blocking a write, a foreground PowerShell command, and
`/fs`.

The same run showed that the Windows shell contract from card 003 does not
hold. A background `Start-Sleep` started, `status` returned, and `stop`
never finished. Closing the session has the same hang. Offline tests that
stop a background task, or close a manager that still owns one, stall the
suite. Foreground commands that exit on their own still complete, which is
why a short live write through the shell can look healthy.

Two other Windows defects showed up in the same pass. Windows PowerShell
5.1 wrote `#< CLIXML` and a progress record, `Preparing modules for first
use.`, into the captured shell output. This host had no `pwsh`, so the
fallback shell is the one users get. Separately, two session-process tests
wait for `ready\n` from a child Python process and receive `ready\r\n`.

Until stop works, a Windows session can leave a command running after the
user or the agent asked to end it. Until the captured output is the command
text, the model and the tests both see PowerShell bookkeeping as if it were
the result.

## What changes

Keep one host shell, PowerShell on Windows, with the same actions as card
003: `run`, `status`, `output` and `stop`. Change the Windows backend so
that contract is true on a normal Windows machine, including a source
checkout.

### Own the real process tree

`spawn_windows_shell` starts the bootstrap with `sys.executable`, waits for
`READY`, then assigns that PID to a kill-on-close Job Object. On this host
`.venv\Scripts\python.exe` is a launcher: the reported PID was the launcher,
and the interpreter that printed its PID was a child,
`Python311\python.exe`. Assignment happens after `READY`, so the real
bootstrap and the PowerShell it starts can already sit outside the job.
`terminate()` then closes the job, the launcher exits, and `stop` waits on
output that the surviving tree still holds open.

The backend must assign the process that actually runs the bootstrap, or
assign before that process creates children, and then prove that `stop`,
timeout, output overflow and session close kill PowerShell and its
descendants. A launcher `python.exe` is part of that proof. The standalone
executable is a separate proof: it has no venv launcher, and it still has
to stop the same tree.

`test_closing_job_stops_assigned_process` currently fails because the
assigned child exits with code 0 after `job.close()`. The runtime fix and
that assertion need to agree on what a killed process returns. A job close
that leaves the command running is the failure that matters.

### Return the command output

Captured Windows output is the merged stdout and stderr of PowerShell.
Progress records and CLIXML are not command output. The shell result the
agent reads should contain the text the command wrote, including a non-zero
exit, without the `#< CLIXML` prefix or the module-preparation trailer.

Prefer `pwsh` when it is installed, as the shell already does. Windows
PowerShell 5.1 remains the fallback and has to meet the same output
contract. Do not require the user to install PowerShell 7 for `stop` or
for a clean `echo`.

### Make the Windows tests describe this machine

The offline suite on this host, after skipping the modules that hang on
stop, finished with 7 failed, 861 passed and 29 skipped. The failures were:

- `tests/agent/test_session_processes.py`: two tests compare a child
  process line with `ready\n` and receive `ready\r\n`.
- `tests/agent/test_shell_process.py` and
  `tests/agent/test_shell_wiring.py`: three tests expect the command text
  and receive that text wrapped in CLIXML.
- `tests/agent/test_shell_win_job.py::test_closing_job_stops_assigned_process`:
  the child exits, with code 0.

`tests/agent/test_session_catalog.py::test_project_listing_rebind_delete`
failed once in the full run and passed when rerun alone. The catalog sorts
by `last_activity` and then `session_id`. Two sessions created in the same
clock tick can reverse the expected newest-first order. Treat that as a
flake to confirm, and make the listing order stable if the timestamps can
tie.

After the runtime fixes, the Windows suite has to finish. Tests that start
a background sleep must stop it. Child-process handshakes must accept the
line ending Windows actually writes, or the child must write bytes. Shell
assertions must use the cleaned command output.

## Why this is LUNA

Windows is a supported local CLI, including the source checkout a developer
uses to change LUNA. The shell stays one tool with host-user rights. This
card does not add a sandbox, a second shell, or a command filter. It makes
the existing Windows ownership and output rules true, so Plan, Confirm,
`/shell stop` and session close mean the same thing they mean on Linux.

## Out of scope

- A Windows sandbox, AppContainer, or any jail inside the LUNA process.
  Card 014 already leaves that to a later card.
- Requiring PowerShell 7, or dropping the Windows PowerShell 5.1 fallback.
- Changing the shell actions, the eight-task limit, log caps, or Plan and
  Confirm.
- Live DeepEval scenarios. Add those after the offline Windows suite can
  finish.
- macOS process ownership.
- npm and standalone release builds, except as a later check that the
  frozen Windows executable stops a background command the same way.

## How to verify

- On Windows, start a background `Start-Sleep`, call `stop`, and see the
  task reach `stopped` with the process tree gone. Repeat with session
  close, `/shell stop`, a timeout, and the output cap.
- Run the same stop path from the source venv and from the standalone
  Windows executable.
- Run `echo` through the shell fallback and read only the command text.
- Run the offline suite on Windows and see it finish, including the shell
  modules that currently hang.
