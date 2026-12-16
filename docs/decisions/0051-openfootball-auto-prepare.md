# 51. The weekly run prepares the OpenFootball branches, without seasons that are submitted already

*Status: accepted (December 2026). Roadmap step 6. Changes decision 50. [All decisions](README.md)*

- **What:**
  - **Submitted seasons are not taken again.** Before it prepares branches, the workflow `Prepare OpenFootball PR` finds the submitted files: the files of the open pull requests of the owner to openfootball/world, and the files of the branches `add-*` of the fork that are not merged. A NEW season in this list gets no branch. A file name in the input `seasons` that is in the list stops the workflow.
  - **The weekly run calls the workflow for all the leagues.** After a good report job, the job `openfootball-prs` runs it (`workflow_call`, `league: all`). Each league with NEW seasons that are not submitted gets a branch. A person examines each branch and opens the pull request, as before.
  - **At most 15 seasons for each branch.** A league with more NEW seasons gets more than one branch: Egypt with 23 seasons gives `add-egypt-premier-league-1997-2015` (15) and `add-egypt-premier-league-2015-2023` (8).
  - **Without the secret, the workflow does nothing.** It writes a warning, and the weekly run does not fail. Thus a copy of the project without the setup of decision 50 still works.
- **Why:** The comparison (decision 49) knows only the files of openfootball/world `master`. A season in an open pull request is NEW until the pull request is merged. Thus a second preparation can put the same season in a second pull request: for example, a new Ghana season gives a new branch name with all 16 Ghana seasons. And a manual start for each league is work that the pipeline can do.
- **How the project did it:** see below.

- **Note (December 2026):** A branch name keeps a letter with an accent as the letter without the accent: "Moçambola" gives `add-mocambola-1980-2015`. Before, the letter became a hyphen (`add-mo-ambola-1980-2015`).

## How the project did it

1. **The module** (`src/african_football/pipeline/openfootball_prepare.py`).
   - `new_seasons()` gets the argument `pending`: paths such as `africa/ghana/2016_gh1.txt`. These seasons are not taken. A name in `only` that is pending is an error.
   - `prepare()` gets `pending` and `max_files` (the oldest seasons first), and writes `files.txt`: the paths of the copied files.
   - The command line gets `--pending FILE` and `--max N`.
2. **The workflow** (`.github/workflows/openfootball-pr.yml`).
   - The trigger `workflow_call`. The input `league` can be `all`.
   - The step `Check the token` gives the output `ok`, and the other steps run only if it is `true`.
   - The step `Find the submitted files` uses `gh api` to read three lists: the numbers of the open pull requests of the owner and their files, then the branches `add-*` of the fork and their files against `master` (the compare API). It writes `pending.txt`.
   - The step `Prepare and push the branches` loops over the leagues (`scheduled codes`, or the one league). For each league, it repeats these steps:
     - Reset the clone to `origin/HEAD` and run the module with `--pending` and `--max`.
     - Add the new `files.txt` to `pending.txt`.
     - Skip a branch that exists. If not, commit and push.
     - Exit code 1 of the module ends the loop for the league.
   - The summary has the title, the link and the description of each new branch.
3. **The weekly run** (`.github/workflows/weekly-pipeline.yml`). The job `openfootball-prs`: `needs: [report]`, `if: needs.report.result == 'success'`, `uses: ./.github/workflows/openfootball-pr.yml` with `league: all` and the secret.
4. **The tests**:
   - `tests/unit/test_openfootball_prepare.py`: pending seasons, a pending season in `only`, the maximum and the next call.
   - `tests/unit/test_scheduled.py`: the job of the weekly run, the order of the steps, the arguments, and the condition on the token.

## Verification

1. The commands of the two steps, locally against a copy of openfootball/world, the branch `submission-files`, and a local bare repository as the fork:
   - With the real submitted files (43: the open pull request of Ghana, and the branches of NPFL and Egypt), no branch.
   - With an empty list, 4 branches: NPFL 5, Ghana 15, Egypt 15 and 8.
2. 4 new unit tests. `actionlint` has no findings. All CI checks pass.

## Trade-offs

- **A closed pull request that was not merged:** its branch `add-*` stays in the fork, so its seasons stay "submitted". Delete the branch to prepare them again.
- **A merged pull request:** its seasons are then in openfootball/world (SAME), and its branch has no more effect. The branch can be deleted.
- **The weekly run can prepare a branch before a person examines the earlier one.** That is correct: each branch has other seasons.
- **The maximum (15) is a choice.** It is the variable `MAX_SEASONS` of the workflow.
