# Test rules

The rules for whoever writes or fixes a test in a project set up by baseline.
Every project's rule file points here, so one change reaches every project.
A project's own rule on tests wins over this page.

## T1. Six words for every test

Every test answers to six words: intent, fixture, failure, layer, owner and gate.

- **Intent.**
  Test only a stated intent: the owner's ask, a standing rule or a bug you fix.
  Name that source in the test.
  No other test is written.
- **Fixture.**
  Use realistic data and real readings, never made-up ones.
- **Failure.**
  The test fails on a bug you can describe, and it makes an assertion.
- **Layer.**
  Use the cheapest layer that sees the intent: a unit test before an integration test, an integration test before an end-to-end one.
- **Owner.**
  One test owns each fact and states it.
  Pin a value only where another consumer depends on it, and read the pin from its source instead of typing it.
- **Gate.**
  Unit tests run on every change.
  Tests that can fail with no code change, because they lean on a network, a simulator or a real service, run when their subject changes and nightly.
  The whole suite runs nightly on the main branch and before a release.

## T2. A test that can fail

- Its expected value is typed, worked out from the input, or read from a constant another test owns.
  It never comes from the code under test.
- It asserts what the code did, never what a stand-in was set to return.
- A failing test is a bug report first.
  Find the cause before you touch its expectation.
- A test that fails only because the product changed on purpose is rewritten when it still serves a stated intent, and deleted otherwise.
- Weakening, skipping or deleting a test that was there before your change waits for the owner's yes.

## T3. See a new test fail once

- Before you hand over a change, run each test it adds or edits once against code it should reject: without your change, or with the guarded behavior broken.
- See it fail, restore the code, and report the break and the failure.
- A test you cannot make fail is yours to repair: make it able to fail, or cut its name and checks to what it proves, and say which.

## T4. How many times a test runs

This applies to a project whose profile names `baseline tests` as its test picker.
A project with no picker keeps its agent app's own count.

- `baseline tests` runs each edited test file three times, with no retries, and alone once.
  That count is the whole rule: it replaces any default of ten runs, such as an agent app's.
- Nobody repeats those runs by hand, before or after the picker.
  A test that passes the picker's three runs has passed the repeat rule.

## T5. An untested changed line

The program lists each line a change adds or edits that no test runs, where the project's full test run writes a coverage file.
It never refuses a change for it, and it prints totals only to inform.
For each listed line, do one of three things:

- Test the intent the line serves, if the owner's ask, a standing rule or a bug you fix needs it.
- Delete the line, if no intent needs it.
- Mark it `baseline:no-cover <reason>` in a comment, if it cannot run where the tests run, such as Windows-only code on a Mac.
  The reason says why.

Never write a test only to cover a line: that is a test with no intent, which T1 forbids.

## What the program checks

- **No retries, no new sleeps.** `baseline lint` refuses every test retry setting, and a sleep in a test beyond the ones listed at setup.
  Fix a flaky test where the fault is: in the code, the test or the runner.
  Wait for a state, never a time.
- **Unit apart from integration.**
  The profile names the command that runs only unit tests, the time limit it sets, and the label that sends a test to the nightly suite.
  A unit test stays in memory: no network, no started programs, no real clock.
  A test that needs more is labeled integration, or labeled for the nightly suite when it can fail with no code change.
  Never raise a unit test's time limit to make room; fake the slow part or move the test.
