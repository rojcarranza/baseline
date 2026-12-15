# Use at work

How baseline sets up a work project: Bitbucket, Bamboo, Jira and Copilot Chat.

A work project lives on Bitbucket, builds on Bamboo, tracks work in Jira and uses Copilot Chat in VS Code, without Copilot CLI.
One profile fact marks it: `"work": true` in `.baseline/profile.json`.
The skill proposes it from the files, such as a Bamboo spec, a Bitbucket remote or Jira keys in the branches and commits, and you confirm.
Personal projects never see these rules, and nothing about an employer is in this project: the Jira key pattern is Jira's own, and each project's profile names its branch prefixes and its secret store.

Nothing commits, pushes or opens a pull request by itself in a work project, and `no-mistakes` is never used.
You review the changes, then commit, push and open the pull request by hand.
`baseline apply` writes the pieces and leaves them uncommitted, then prints the command that commits them, with a message that starts with the Jira key of the branch.
Every run names each piece that is still uncommitted, so the command from the last run commits the whole setup.
On the default branch, or on a branch without a key, it stops and asks you for a branch named `<prefix>/<KEY>-<topic>`.

| Rule | At work |
| --- | --- |
| 1 | `AGENTS.md` only, with a work block; no `CLAUDE.md` is written. Text in `.github/copilot-instructions.md` stops `apply`: decide with the team where the rules live first |
| 4 | A Copilot `preToolUse` guard refuses `--no-verify`, force pushes, `core.hooksPath` changes, git aliases that hide them and joined line continuations. In a work project it also refuses every `git commit`, `git push`, `git merge`, `git pull`, `git rebase`, `git revert`, `git cherry-pick` and `git am` the agent runs, so you make each commit and push by hand, in your own terminal; the project is the folder the agent works in, read from its profile. It sits in `~/.copilot/settings.json` (or `$COPILOT_HOME`), so no teammate is blocked; `baseline guard --write` puts it there and `baseline doctor` checks it |
| 7 | Branches are `<prefix>/<KEY>-<topic>` with the prefixes the project's profile names (`branch_prefixes`, read from the project's branches), plus `release/<version>` and `hotfix/<version>`. A `commit-msg` hook refuses a subject that does not start with a Jira key. The push hook reads only the commits a push adds |
| 8 | Reads nothing: a Bitbucket project's settings are the team's |
| 9 | The profile's `secret_store` names where secrets live, and the work block says so |
| 19 | The work block tells the agent never to commit, push or open a pull request, and to stop for your review; `no-mistakes` is never used |
| 14, 15 | Off |
| 21 | Report only: the untested lines of a change are listed and never refused |

Doctor, in a work project, lists git, Python, the hook path, the guard and the project's linters, and none of the personal tools.

### Install on a Windows PC, by hand

In Git Bash:

```
git clone https://github.com/rojcarranza/baseline.git ~/.baseline
echo 'export PATH="$HOME/.baseline/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
baseline guard --write
```

In Ubuntu on WSL, run the same lines: WSL keeps its own copy in its Linux home folder.
Keep work clones in the Linux home, not under `/mnt/c`, and install the project's linters inside WSL.
If the clone stops on an ssh error, your git settings rewrite https to ssh: put `GIT_CONFIG_GLOBAL=/dev/null` in front of the clone once.
Then run `baseline doctor` inside a work clone once its profile has `"work": true`: doctor reads the profile, so it lists only the work pieces from then on.
In a new clone with no profile yet, it shows the personal list instead (the eleven tools and the personal rule file, ending "add the missing items" with exit 1).
Ignore that list at work: the Copilot Chat setup below writes the profile, and doctor run after it lists the work pieces.
Update later with `git -C ~/.baseline pull --ff-only`.

### Turn the hooks on in every new clone

Git keeps the hook path in each clone's own settings, so a new clone of a work project starts with its hooks off: a commit without a Jira key and a push with no gate run both go through.
Run this once in every new clone, on any branch, before your first commit, on a computer where baseline is installed:

```
git config core.hooksPath .githooks
```

That covers a teammate's clone, your second computer and a fresh clone of your own.
Until you run it, `baseline doctor` in the clone lists the hook path as missing and names this command.
The gate's first run also sets it, so until then a commit without a key is caught only when you push, and a push made before that run is not checked at all.

### Let Copilot Chat set up a project

1. In VS Code settings, set `chat.tools.terminal.terminalProfile.windows` to Git Bash.
   For WSL, open the project with the WSL extension.
2. Optional: copy `~/.baseline/skills/baseline` into `~/.copilot/skills` to get `/baseline` in the chat menu, where your plan offers skills.
3. In VS Code's Agent Customizations editor, open Hooks and check that the guard is listed, and pick Copilot as the Session Target: only the Copilot harness reads `~/.copilot/settings.json`, and an organization can turn hooks off, in which case rule 4 can pass while the guard never runs.
4. In the project's terminal, create and switch to the keyed branch yourself, such as `git switch -c feature/PROJ-123-baseline-setup`, with a prefix the project's branches already use.
5. Open the project, switch Copilot Chat to agent mode, and paste the prompt below with your Jira key.
6. When it finishes, read every change on the branch.
   Then run the commit command the last `apply` printed, run `baseline gate`, run `git push origin <branch>`, and open the Bitbucket pull request with the key in its title.

The prompt:

```
Set up this repository to my baseline standard.
Use agent mode and run every command in this terminal; Copilot CLI is not available.
1. Run `baseline help`. If the command is not found, stop and tell me; do not install anything.
2. Read ~/.baseline/skills/baseline/SKILL.md and follow it from top to bottom, using its work steps. It is the whole contract, and its stop list wins over anything below.
3. This is a work project: it lives on Bitbucket, builds on Bamboo and tracks work in Jira. Say so in .baseline/profile.json as the skill's work steps describe, and show me what you read before you write it.
4. The Jira key for this setup is PROJ-123. Never create or switch branches: if the current branch carries no key, stop and tell me.
5. Never commit, push or open a pull request. Stop and ask me to review the changes first. Never use --no-verify, force a push or change core.hooksPath. Never edit Bamboo Specs or Bitbucket settings. Never install a tool, print a secret or open a website.
6. Ask me before you write any value you could not read from a file in this repository.
Finish with what you found, what the program wrote, what you wrote, and what is left for me.
```

Copilot Free includes agent mode with a small monthly allowance, and GitHub lists Copilot Chat skills in IDEs as not in Free, so `/baseline` may not show there; the pasted prompt works either way.
Copilot Pro is needed only if that allowance runs out.
