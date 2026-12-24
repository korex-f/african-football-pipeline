"""
Tests for the command line of the scheduled run (pipeline/scheduled.py,
decision 46) and for the structure of its workflow file.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

from african_football.pipeline import scheduled
from african_football.pipeline.scheduled import main, read_summaries, split_codes

WORKFLOW = Path(__file__).parents[2] / ".github" / "workflows" / "weekly-pipeline.yml"


def _summary(code: str, failed: list[str] | None = None) -> dict:
    return {
        "league": code,
        "seasons": 2,
        "complete": 1,
        "failed": failed or [],
        "skipped": 3,
        "discovery_errors": {},
        "submission_files": 4,
        "held_back": {},
        "checks": {},
        "report": f"{code}: 2 season(s)",
    }


def test_split_codes_reads_spaces_and_commas() -> None:
    assert split_codes(" npfl, gh_pl  eg_pl ") == ["npfl", "gh_pl", "eg_pl"]
    assert split_codes("") == []


def test_codes_writes_all_the_leagues_as_json(capsys) -> None:
    assert main(["codes"]) == 0
    codes = json.loads(capsys.readouterr().out)
    assert {"npfl", "gh_pl", "eg_pl"} <= set(codes)
    assert len(codes) > 3


def test_codes_writes_the_chosen_leagues(capsys) -> None:
    assert main(["codes", "--leagues", "gh_pl npfl"]) == 0
    assert json.loads(capsys.readouterr().out) == ["npfl", "gh_pl"]


def test_codes_refuses_an_unknown_league() -> None:
    with pytest.raises(ValueError):
        main(["codes", "--leagues", "xx_pl"])


def test_league_writes_the_summary(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(scheduled, "run_one_league", lambda code: _summary(code))
    target = tmp_path / "out" / "gh_pl.json"

    assert main(["league", "gh_pl", "--summary", str(target)]) == 0
    assert json.loads(target.read_text())["league"] == "gh_pl"


def test_league_passes_seasons_and_no_resume(monkeypatch, tmp_path) -> None:
    seen: list[tuple[str, set[str] | None, bool]] = []

    def fake_run(code: str, *, labels: set[str] | None = None, resume: bool = True):
        seen.append((code, labels, resume))
        return _summary(code)

    monkeypatch.setattr(scheduled, "run_one_league", fake_run)
    target = tmp_path / "out" / "dz_l1.json"

    assert (
        main(
            [
                "league",
                "dz_l1",
                "--summary",
                str(target),
                "--seasons",
                "1969/1970 1970/1971",
                "--no-resume",
            ]
        )
        == 0
    )
    assert seen == [("dz_l1", {"1969/1970", "1970/1971"}, False)]


def test_read_summaries_reads_subfolders(tmp_path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "npfl.json").write_text(json.dumps(_summary("npfl")))
    (tmp_path / "gh_pl.json").write_text(json.dumps(_summary("gh_pl")))
    assert [s["league"] for s in read_summaries(tmp_path)] == ["npfl", "gh_pl"]


def test_report_passes_and_writes_the_step_summary(monkeypatch, tmp_path) -> None:
    (tmp_path / "gh_pl.json").write_text(json.dumps(_summary("gh_pl")))
    step_summary = tmp_path / "step.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step_summary))

    assert main(["report", str(tmp_path), "--codes", '["gh_pl"]']) == 0
    text = step_summary.read_text()
    assert "Pipeline run: OK" in text
    assert "TOTAL: 1 league(s)" in text


def test_report_fails_for_a_league_without_a_summary(monkeypatch, tmp_path) -> None:
    (tmp_path / "gh_pl.json").write_text(json.dumps(_summary("gh_pl")))
    step_summary = tmp_path / "step.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step_summary))

    assert main(["report", str(tmp_path), "--codes", '["gh_pl", "npfl"]']) == 1
    assert "Pipeline run: FAILED" in step_summary.read_text()


def test_report_fails_for_a_failed_season(tmp_path) -> None:
    (tmp_path / "gh_pl.json").write_text(json.dumps(_summary("gh_pl", ["2018"])))
    assert main(["report", str(tmp_path), "--codes", '["gh_pl"]']) == 1


def test_the_workflow_has_the_schedule_and_the_jobs() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text())
    # YAML 1.1 reads the key 'on' as True.
    triggers = workflow[True]
    crons = [entry["cron"] for entry in triggers["schedule"]]
    assert crons == ["0 2 * * 1", "0 2 * * 4"]
    assert "leagues" in triggers["workflow_dispatch"]["inputs"]
    assert "seasons" in triggers["workflow_dispatch"]["inputs"]
    assert triggers["workflow_dispatch"]["inputs"]["no_resume"]["default"] is False

    jobs = workflow["jobs"]
    assert set(jobs) == {
        "prepare",
        "league",
        "report",
        "openfootball-prs",
        "keep-cache",
    }
    assert jobs["league"]["strategy"]["fail-fast"] is False
    assert jobs["report"]["permissions"] == {"contents": "write"}
    assert workflow["permissions"] == {"contents": "read"}
    # The run step stops before the job timeout, thus the cache is saved.
    run_step = next(s for s in jobs["league"]["steps"] if s["name"] == "Run the league")
    assert run_step["timeout-minutes"] < jobs["league"]["timeout-minutes"]


def test_the_parser_checks_the_files_before_the_branch_gets_them() -> None:
    # Decision 48: a file that OpenFootball cannot read stays off the branch.
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["report"]["steps"]
    names = [step["name"] for step in steps]
    check = names.index("Check the submission files with the parser")
    assert names.index("Export the submission files") < check
    assert check < names.index("Commit the files to the branch submission-files")
    assert steps[check]["run"] == "scripts/check_football_txt.sh data/submission"
    # The report runs also after a failed check.
    assert names[-1] == "Report"
    assert steps[-1]["if"] == "always()"


def test_the_ci_checks_sample_files_with_the_parser() -> None:
    ci = yaml.safe_load((WORKFLOW.parent / "ci.yml").read_text())
    runs = [step.get("run", "") for step in ci["jobs"]["openfootball"]["steps"]]
    assert "uv run python scripts/write_football_txt_samples.py samples" in runs
    assert "scripts/check_football_txt.sh samples" in runs


def test_the_comparison_is_before_the_commit_and_does_not_stop_it() -> None:
    # Decision 49: COMPARISON.md goes to the branch with the files.
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["report"]["steps"]
    names = [step["name"] for step in steps]
    compare = names.index("Compare the files with openfootball/world")
    assert names.index("Check the submission files with the parser") < compare
    assert compare < names.index("Commit the files to the branch submission-files")
    assert steps[compare]["continue-on-error"] is True
    assert "--out data/submission/COMPARISON.md" in steps[compare]["run"]


def test_the_openfootball_pr_workflow_only_prepares_a_branch() -> None:
    # Decision 50: a person opens the pull request; the workflow only pushes
    # a branch to the fork, with the secret OPENFOOTBALL_TOKEN.
    text = (WORKFLOW.parent / "openfootball-pr.yml").read_text()
    workflow = yaml.safe_load(text)
    assert set(workflow[True]) == {"workflow_dispatch", "workflow_call"}
    assert workflow[True]["workflow_call"]["inputs"]["league"]["default"] == "all"
    assert workflow[True]["workflow_call"]["inputs"]["seasons"]["default"] == ""
    assert workflow["permissions"] == {"contents": "read"}
    assert "OPENFOOTBALL_TOKEN" in text
    steps = workflow["jobs"]["prepare"]["steps"]
    # No step opens the pull request (the summary only shows the command).
    lines = [line.strip() for s in steps for line in s.get("run", "").splitlines()]
    assert not any(line.startswith("gh pr create") for line in lines)
    pushes = [s["run"] for s in steps if " push --quiet" in s.get("run", "")]
    assert len(pushes) == 1
    assert "http.https://github.com/${OWNER}/world.git.extraheader" in pushes[0]
    assert "@github.com" not in pushes[0]


def test_the_weekly_comparison_also_writes_json() -> None:
    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["report"]["steps"]
    compare = next(
        s for s in steps if s["name"] == "Compare the files with openfootball/world"
    )
    assert "--json data/submission/COMPARISON.json" in compare["run"]


def test_the_weekly_run_prepares_the_branches_after_the_report() -> None:
    # Decision 51: after a good report, branches for all the leagues.
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    job = jobs["openfootball-prs"]
    assert job["needs"] == ["report"]
    assert job["if"] == "needs.report.result == 'success'"
    assert job["uses"] == "./.github/workflows/openfootball-pr.yml"
    assert job["with"] == {"league": "all", "seasons": ""}


def test_submitted_files_are_found_before_the_branches_are_made() -> None:
    # Decision 51: open pull requests of the owner and branches add-* of the
    # fork give the pending list; the module gets it with a maximum.
    workflow = yaml.safe_load((WORKFLOW.parent / "openfootball-pr.yml").read_text())
    steps = workflow["jobs"]["prepare"]["steps"]
    names = [step["name"] for step in steps]
    find = steps[names.index("Find the submitted files")]["run"]
    assert "pulls?state=open" in find and "grep '^add-'" in find
    make = steps[names.index("Prepare and push the branches")]["run"]
    assert names.index("Find the submitted files") < names.index(
        "Prepare and push the branches"
    )
    assert "--pending pending.txt" in make and '--max "$MAX_SEASONS"' in make
    # Without the secret, the workflow does nothing (no failure).
    token_idx = names.index("Check the token")
    assert names.index("Check GitHub App credentials") < token_idx
    assert names.index("Mint GitHub App token") < token_idx
    assert all(
        step.get("if") == "steps.token.outputs.ok == 'true'"
        for step in steps[token_idx + 1 :]
    )


def test_workflows_never_embed_tokens_in_git_urls() -> None:
    for name in ("weekly-pipeline.yml", "openfootball-pr.yml"):
        text = (WORKFLOW.parent / name).read_text(encoding="utf-8")
        assert "@github.com" not in text
        assert "GIT_CONFIG_KEY_0=" in text
        assert "::add-mask::$auth" in text


def test_weekly_workflow_uses_content_hashed_cache_keys_and_scoped_db_secret() -> None:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    # DATABASE_URL is scoped only to jobs that connect to PostgreSQL.
    assert "DATABASE_URL" not in workflow.get("env", {})
    jobs = workflow["jobs"]
    assert (
        jobs["prepare"]["env"]["DATABASE_URL"]
        == "${{ secrets.MIGRATOR_DATABASE_URL || secrets.DATABASE_URL }}"
    )
    for db_job in ("league", "report"):
        assert jobs[db_job]["env"]["DATABASE_URL"] == "${{ secrets.DATABASE_URL }}"
    for non_db_job in ("keep-cache", "openfootball-prs"):
        assert "DATABASE_URL" not in jobs[non_db_job].get("env", {})

    steps = {s["name"]: s for s in jobs["league"]["steps"]}
    assert "Hash the raw store" in steps
    save_step = steps["Save the raw store"]
    assert save_step["with"]["key"] == (
        "raw-${{ matrix.code }}-${{ steps.raw_hash.outputs.hash }}"
    )
    assert "cache-matched-key" in save_step["if"]


def test_all_third_party_workflow_actions_are_sha_pinned() -> None:
    sha_ref = re.compile(
        r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*@[0-9a-f]{40}$"
    )
    workflow_files = sorted(WORKFLOW.parent.glob("*.yml"))
    assert workflow_files
    for path in workflow_files:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job in data.get("jobs", {}).values():
            job_uses = job.get("uses")
            if job_uses and not job_uses.startswith("./"):
                assert sha_ref.match(job_uses), f"{path.name}: unpinned {job_uses}"
            for step in job.get("steps", []):
                uses = step.get("uses")
                if uses and not uses.startswith("./"):
                    assert sha_ref.match(uses), f"{path.name}: unpinned {uses}"


def test_openfootball_pr_artifact_name_is_sanitized() -> None:
    workflow = yaml.safe_load(
        (WORKFLOW.parent / "openfootball-pr.yml").read_text(encoding="utf-8")
    )
    steps = {s["name"]: s for s in workflow["jobs"]["prepare"]["steps"]}
    assert "artifact_league=" in steps["Check the token"]["run"]
    assert steps["Upload the pull request texts"]["with"]["name"] == (
        "openfootball-pr-${{ steps.token.outputs.artifact_league }}"
    )


def test_airflow_dockerfile_installs_locked_dependencies() -> None:
    dockerfile = (Path(__file__).parents[2] / "airflow" / "Dockerfile").read_text(
        encoding="utf-8"
    )
    assert "uv export --frozen --no-dev --no-emit-project" in dockerfile
    assert "--require-hashes" in dockerfile
    assert "pip install --no-cache-dir --no-deps ." in dockerfile
