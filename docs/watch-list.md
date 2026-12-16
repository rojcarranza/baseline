# Choosing the projects baseline watches

The list `baseline fleet` audits and how to change it.

`baseline fleet` checks only the projects you put on this computer's watch list, so you choose what the weekly audit looks at and change it whenever you like.
The rules hold no watch list.

- The list is the file `$XDG_CONFIG_HOME/baseline/projects`, or `~/.config/baseline/projects` when that variable is unset.
  It lives outside the baseline copy, so an update never touches it.
  It holds one project folder per line; a line that starts with `#` is a comment and stays when you add or remove.
- `baseline fleet add [folder]...` adds each folder, by default the current one.
  It stores the top of the main working copy, so a subfolder, a gate run worktree or a task worktree adds its main clone.
  A folder under your home folder is written as `~/...`.
  A folder outside a git working copy is refused and the list stays as it was.
- `baseline fleet remove <name or folder>...` takes a project off the list and never touches the project: its hook, gate and rules stay.
  A name that matches two entries is refused and both folders are listed; give the folder instead.
  A project's name is its folder's name.
- `baseline fleet list` prints each entry's name and folder, MISSING where the folder is gone, then the count.
- `baseline fleet` fetches each listed project's default branch and checks that commit, never the folder as it is, so a clone that lags origin, or sits on a task branch, answers for main.
  The branch is the one `origin/HEAD` names, else the one the remote names, else `main` or `master`.
  Each line carries the compliance figure and the short commit it checked, such as `GAP      beta     2 of 10 (20%)  1a2b3c4: push-hook, size-limit`.
  The fetch moves only the branch's remote-tracking ref: no working copy file, local branch, tag, `FETCH_HEAD` or `origin/HEAD` changes, and it never waits for a password: git's own prompts are off and, on macOS, Linux and WSL, git and ssh run without a terminal.
  When the fetch fails, the line checks the last fetched branch and says why it was not fetched, for example `1a2b3c4 (not fetched: ... does not appear to be a git repository; last fetched origin/main)`.
  A folder with no origin, or none that names a branch, is checked as it is and the line says so.
  The rules that read the clone's own setup, such as the push hook turned on in the clone, still read the clone.
- The file is written whole beside itself and renamed, so a crash never leaves half a list.
  Another computer keeps its own list; copy the file where the folder layout matches.
