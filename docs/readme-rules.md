# README rules

Twelve rules for a project's README, with the budgets they set.
They come from measuring the READMEs of 60 popular public projects in December 2026 and from three published guides, four studies and one survey.
The sample was chosen by reputation, so the rules describe what popular READMEs share, not what makes a project popular.
`templates/README.md` is the structure that follows them; copy it, fill it in and delete its closing comment.

## Budgets

| Budget | Limit |
| --- | --- |
| Opening sentence | 25 words or fewer |
| Everything above Install | 150 words or fewer |
| First command | within the first 60 lines |
| Sections | 5 to 8 |
| Whole README | under 1,200 prose words |
| Badges | 0 to 3 |
| Line | one sentence |

One extra section is fine when the project needs it, such as How it works in 5 sentences, or Security.

## The rules

1. Open with one sentence saying what it is and who it is for, 25 words or fewer.
   43 of 60 do; the median first paragraph is 11 words.
2. Show it before explaining it: a screenshot, a demo or a short terminal transcript.
   50 of 60 put an image above the first heading, logos included.
3. State the problem and the benefits above Install, in 150 words or fewer.
   50 of 60 reach their first heading within 150 words.
   A study of 393 repositories found purpose is what READMEs most often lack.
4. Put the first command within the first 60 lines.
   Of the 47 that have a command, 30 do; the median is line 48.
5. Keep one order: introduction, Install, Quick start, Usage, Documentation, Contributing, License.
   A library may show an example before Install.
6. Keep 5 to 8 sections.
   The median is 6.
7. Keep the README to what a new reader needs, under 1,200 words.
   45 of 60 are, and 44 of 60 link to docs pages.
   A README that is the tool's whole manual may run longer, and it still opens with what the project is.
8. Keep maintainer sections to a few lines and a link.
   The median Contributing section is 30 words and the median License section 11.
9. Use 0 to 3 badges, each for a live fact such as version, build or license.
10. Leave out what GitHub or another file already gives: a table of contents, a status section, a changelog, a roadmap.
11. Prefer lists and commands to long paragraphs, one sentence per line.
    Studies of thousands of repositories link lists and images to popularity.
12. Keep it true: update the README in the same pull request as the change, and delete lines that expire.

## Where the noise goes

- Release notes and status lines go to CHANGELOG.md or the releases page.
- Design, internals and version pins go to docs/ARCHITECTURE.md.
- The full command reference goes to a docs page or the tool's own help.
- Repository layout, build, test and release steps go to CONTRIBUTING.md.
- Index tables above Install go to their own page.
- Lines that expire are deleted.

Text is moved and linked, never deleted.
