# Lint

How the gate's lint runs, the six searches and the project's own check file.

The gate's lint is one command, `baseline lint .`, so every step runs and every failure is listed.
The project's own lint commands live in the profile as named `lint_steps`, one command each.
A step that fails is a finding when its output names a file and line, as compilers and linters do.
The file and line may start the line, as in `path:line: message`, or sit on a line of their own under the message, as in ruff's default `--> path:line:col`, and both count the same.
ESLint's default format names the file alone on a line with each finding's `line:col` under it, and shellcheck's default writes `In path line N:` with one `^--` line under it for each finding; both count as many findings as a one-line format, such as `shellcheck -f gcc` or ESLint's `unix` formatter, which ESLint 9 moved out of its core into the eslint-formatter-unix package.

```mermaid
flowchart LR
    prof[".baseline/profile.json<br/>lint_steps: swift-format,<br/>golangci-lint, generator check"]
    run["baseline lint .<br/>every step, never stopping<br/>six searches, size check,<br/>secret scanner<br/>fails on a new finding"]
    known[".baseline-lint-known<br/>check, path, count<br/>written by apply<br/>may shrink, never grow"]
    prof --> run
    run <--> known
```

Today's findings are listed by `baseline apply`, so a new linter starts strict without a mass fix first.
A file may not gain findings, and apply lowers a count when a file has fewer.
A check that is not on the list yet fails until apply lists it.
A step that exits without naming a file and line, such as a linter not installed on this computer, counted nothing.
Apply then keeps that step's listed findings as they were, and leaves a step not yet listed off the list until it runs.

Each language needs a step that runs its linter: swift-format or swiftlint for Swift, ruff for Python, golangci-lint for Go, eslint or biome for JavaScript and TypeScript, checkstyle, spotbugs, pmd or spotless for Java, shellcheck for shell, and for Rust both `cargo fmt --check` and `cargo clippy` with warnings as errors (`-D warnings`).
A step that runs a package script by name, such as `npm run lint`, `pnpm lint` or `npm --prefix web run lint`, counts the linter that script names in its package.json, and a script that runs another script by name counts that one's linter too.
A run the check does not follow, such as one across a workspace's packages or through turbo or npm-run-all, counts only when the step names its linter itself, such as `npx eslint .`.
A file generator gets a step that runs it and fails when its output differs from the committed files.
Where the code has layers, a step checks their imports: golangci-lint's depguard for Go, package targets for Swift.

A folder whose files a tool writes, such as a design tool's export, is named in the profile's `generated_folders`, such as `["docs/design-export"]`.
The size limit, the six searches and the linter for each language skip it, as they skip dependency and build folders such as `node_modules`.
The secret scanner still reads it.

The six searches:

| Search | Finds | In |
| --- | --- | --- |
| `one-sentence` | A line of prose with more than one sentence | Markdown files, outside code, tables and the baseline's own blocks |
| `test-asserts` | A test function that asserts nothing | Python, Go, Swift, Rust, Java and JavaScript tests |
| `test-sleep` | A fixed sleep; a test waits for state instead | All tests |
| `test-process` | A test that starts a program | Unit tests; UI, end-to-end and integration folders may |
| `ui-structure` | A control found by its place on screen, not its name or role | UI and end-to-end tests |
| `test-retry` | A test retry setting, such as pytest reruns, a Jest or Vitest retry count, Xcode's retry on failure, Surefire's `rerunFailingTestsCount` above 0 or a `retries` setting in cargo-nextest's `nextest.toml`; never listed, so each one fails | Tests and test runner settings |

In Rust a file in `tests/` or named `*_test.rs` is searched whole, helpers included.
Any other Rust file is searched only inside the functions marked `#[test]` or `#[tokio::test]`, since the product's own code may sleep, start programs or hold retry text.
A file in the crate's `tests/` folder is an integration test, which may start programs; a `tests` folder under `src` is unit test code.

A line that must stay takes the marker `baseline:allow-<search>`, such as `baseline:allow-test-sleep`.
`baseline lint --fix` puts each sentence on its own line, indented under its list item.
It rewrites only a doc that fails, so a doc within its listed count stays as it is.

## Public projects and the project's own check file

A project that is public sets `"public": true` in its profile.
Its block then names the test rules by their public address, `https://github.com/rojcarranza/baseline/blob/main/rules/test-rules.md`, so no line points at `~/.baseline`.
The profile's `test_rules` overrides that: a path inside the project, an address, or `none` to leave the test rules to the project.
A public profile with `"uses_secrets": false` also gets no Infisical line in its block; a private project keeps it whatever its profile says.
Cargo's `target` folder is never read.

A project that keeps its check commands in its own file names it as `checks_file` in the profile, such as `"checks_file": "roj.toml"`.
The file's `[checks]` table gives each command a name: `test` is the test entry and every other name is a lint step.
The profile then holds no `test_command` or `lint_steps` of its own, and a second copy is an error.
The proof owner reads the same test entry, so a workflow that runs `cargo nextest run` on pull requests, on any number of systems, makes `ci:<workflow>` hold.
