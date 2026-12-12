# 50. A manual workflow prepares the OpenFootball pull request; a person opens it

*Status: accepted (December 2026), changed by [decision 51](0051-openfootball-auto-prepare.md): the weekly run calls the workflow for all the leagues, and submitted seasons are not taken again. Roadmap step 6, the last part of the OpenFootball submission. Follows decisions 47 to 49. [All decisions](README.md)*

- **What:** The workflow `Prepare OpenFootball PR` (`.github/workflows/openfootball-pr.yml`) puts the NEW seasons of one league on a branch of the fork of openfootball/world:
  - It starts by hand, with a league code and, optionally, a list of file names.
  - It takes the NEW seasons from `COMPARISON.json` of the branch `submission-files` (decision 49), copies them to `africa/<country>/` of a clone of openfootball/world, and commits them with the name and GitHub no-reply address of the repository owner.
  - It pushes a branch such as `add-ghana-premier-league-1999-2026` to the fork, and shows the link that opens the pull request, the title and the description.
  - A person examines the branch and opens the pull request. The workflow does not open it.
- **Why:** The goal of the project is the files for an OpenFootball submission, with no hand work. But a pull request to openfootball/world goes to a project of other people: a person must examine it, and an automatic pull request each week would be spam. Thus the work is automatic up to the last click.
- **How the project did it:** see below.

## The rules

- **Only NEW seasons.** A SAME season is in openfootball/world already. A DIFFERENT season needs a person to examine the differences; a correction is a separate pull request, made by hand. A file name in the list that is not a NEW season of the league stops the workflow.
- **One league for each pull request.** The earlier pull requests of the project to openfootball/world (for example #22, "Add Ghana Premier League seasons 2021-2023") have one league each. The title, the branch name and the description have the same form.
- **The branch starts from the newest openfootball/world**, not from the fork. Thus the pull request has no old changes. The clone is blobless and not shallow: a push from a shallow clone can fail if the fork is behind.
- **The workflow never replaces a branch.** If the fork has the branch already, the workflow stops. Delete the branch in the fork, or choose other seasons.
- **The token can write only to the fork.** It is a fine-grained token for one repository, with only "Contents: Read and write".

## Setup (once)

1. A fork of openfootball/world in the account of the owner of this repository (for this project: `korex-f/world`, which exists).
2. A fine-grained personal access token: GitHub > Settings > Developer settings > Personal access tokens > Fine-grained tokens > Generate new token.
   - Repository access: "Only select repositories", the fork.
   - Repository permissions: "Contents: Read and write" (GitHub adds "Metadata: Read").
   - An expiry date. When the token expires, make a new one and do step 3 again.
3. The repository secret: `gh secret set OPENFOOTBALL_TOKEN`, then paste the token.

## Use

1. Read `COMPARISON.md` on the branch `submission-files`: which seasons of the league are NEW.
2. Actions > Prepare OpenFootball PR > Run workflow. `league` is the league code (for example `gh_pl`). `seasons` is empty (all NEW seasons) or a list of file names (for example `2016_gh1.txt 2019_gh1.txt`).
3. The run summary has the link. Examine the branch in the fork (the files and the commit), then open the pull request with the link. The description is in the summary and in the artifact.

## How the project did it

1. **The selection and the text** (`src/african_football/pipeline/openfootball_prepare.py`).
   - `new_seasons()` takes the NEW entries of the country and the submission code of the league, and reads the header of each file (`# Date`, `# Teams`, `# Matches`, `# Stages`, `# Source`). For a season with more than one stage, the description gives the matches of each stage (decision 51): `# Teams` counts all the teams, and in a season with groups they do not all play each other (Egypt 2013/2014: two groups of 11, 227 matches).
   - `year_span()` gives the years for the title (`2021-2023` for 2021/22 and 2022/23).
   - `branch_name()`, `pr_title()` and `pr_body()` make the texts.
   - `prepare()` copies the files and writes `title.txt`, `body.md` and `branch.txt`. It returns no branch if the league has no NEW season (exit code 1).
2. **The JSON of the comparison** (`openfootball_compare.py --json`). The weekly run writes `COMPARISON.json` next to `COMPARISON.md`.
3. **The workflow** (`.github/workflows/openfootball-pr.yml`).
   - Stop if the secret is not set.
   - Check out this repository and the branch `submission-files`.
   - Clone openfootball/world (blobless) and run the module.
   - Read the name and the id of the owner with `gh api users/<owner>`.
   - Stop if the fork has the branch. Commit, and push with the token.
   - Upload the text as an artifact, and write the link and the text to the run summary.
4. **The tests** (`tests/unit/test_openfootball_prepare.py`, `tests/unit/test_scheduled.py`): only NEW seasons of the league, a refused season, the copied files and the texts, a singular title, a league without NEW seasons; the workflow starts only by hand, reads the token, pushes once and opens no pull request.

## Verification

1. The module with the live data (63 files, a copy of the database, the comparison of decision 49): Ghana 15 NEW seasons (`Add Ghana Premier League seasons 1999-2026`), NPFL 5, Egypt 23. Each description has the teams, the matches, the dates and the source of each season.
2. The commands of the push step against a local copy of openfootball/world and a local bare repository as the fork: one commit with the 15 Ghana files and no other change; a second push of the same branch stops.
3. 8 new unit tests. `actionlint` has no findings. All CI checks pass.

## Trade-offs

- **The first real run needs the setup.** The workflow was not run on GitHub before the token exists.
- **A token expires.** A failed run with an authentication error means a new token.
- **The description is in English and has a fixed form.** A person can change it before opening the pull request.
- **A large pull request** (Egypt: 23 seasons) can be difficult to examine. The input `seasons` can divide it.
