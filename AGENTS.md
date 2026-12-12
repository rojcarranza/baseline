# baseline - instructions for agents
A skill and a check program that bring any personal project up to one standard setup.
The skill is `skills/baseline/SKILL.md`, the program is `bin/baseline`, and the rules are `rules/rules.json`.
## Layout
- skills/baseline: the agent's contract. Keep it under 500 lines and free of command options.
- baselinelib: the program, Python standard library only.
- rules: the rule list. One file owns every rule, and README.md's six rules are produced from it.
- tests: sample projects and the exact report each must print.
## Run and test
- Run: `bin/baseline help`
- Quick check, before the one push: `python3 -B -m compileall -q baselinelib bin tests && scripts/gate`
- Test and gate: `scripts/gate`
<!-- baseline:start v2 - kept current by baseline -->
## Working rules
- Find or create the issue first. Name the branch `<type>/<short-topic>`.
- Run the quick check, then push once through the gate: `no-mistakes axi run --intent-file <file> --skip pr,document,ci,test,intent,review,push`, then `git push origin <branch>`.
- Secrets live in Infisical. Never commit one or put one on a command line.
- No code file over 1,000 lines.
- Keep the README and documents current in the same pull request.
- Read VISION.md before judging what is worth building, once it exists.
- Write and fix tests by the test rules in `~/.baseline/rules/test-rules.md`.
<!-- baseline:end -->
## Project rules
- A rule change edits `rules/rules.json`, then `bin/baseline readme --write`, then the tests' expected reports.
- The program asks no questions and never reads stdin.
- A test states the exact report it expects. Never compute an expected report with the code under test.
## Maintaining this file
Keep it for what almost every session here needs.
Do not repeat the code or the personal rule file.
Prefer pruning to adding.
