"""The merge script in .claude/hooks/merge.py: the one way Claude merges without asking the owner. It
merges only a pull request of this repo whose required checks all passed on the commit this computer
last pushed, and merges exactly that commit. GitHub and git are faked here; nothing is merged."""

from __future__ import annotations

import importlib.util
import json

import pytest

from depop_seller import config

_spec = importlib.util.spec_from_file_location("merge", config.PROJECT_ROOT / ".claude" / "hooks" / "merge.py")
merge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(merge)

HEAD = "abc1234def"
GREEN = {"windows-latest": ["SUCCESS"], "macos-latest": ["SUCCESS"]}


def _github(checks=None, **fields):
    pr = {"state": "OPEN", "isDraft": False, "baseRefName": "main", "mergeStateStatus": "CLEAN",
          "headRefName": "my-change", "headRefOid": HEAD,
          "statusCheckRollup": [{"name": name, "conclusion": result}
                                for name, results in (GREEN if checks is None else checks).items() for result in results]}
    pr.update(fields)
    return json.dumps(pr)


@pytest.fixture
def world(monkeypatch):
    """A fake git and gh: `world` holds what they answer, and `calls` what was run."""
    state = {"origin": "https://github.com/doyoungp-dev/depop-seller.git", "pushed": HEAD, "pr": _github(),
             "merge": (0, ""), "calls": []}

    def run(*args):
        state["calls"].append(args)
        if args[:3] == ("git", "remote", "get-url"):
            return (0, state["origin"]) if state["origin"] else (2, "no remote")
        if args[:2] == ("git", "rev-parse"):
            return (0, state["pushed"]) if args[-1] == "refs/remotes/origin/my-change" and state["pushed"] else (1, "")
        if args[:3] == ("gh", "pr", "view") and "--jq" in args:
            return 0, state.get("after", "OPEN")
        if args[:3] == ("gh", "pr", "view"):
            return (0, state["pr"]) if state["pr"] is not None else (1, "could not connect")
        if args[:3] == ("gh", "pr", "merge"):
            return state["merge"]
        raise AssertionError(args)

    monkeypatch.setattr(merge, "run", run)
    return state


def _merged(state) -> list[tuple[str, ...]]:
    return [c for c in state["calls"] if c[:3] == ("gh", "pr", "merge")]


def test_a_green_pull_request_is_merged_at_exactly_the_commit_that_was_checked(world, capsys):
    assert merge.main(["9"]) == 0
    assert _merged(world) == [("gh", "pr", "merge", "9", "--repo", "doyoungp-dev/depop-seller", "--squash",
                               "--delete-branch", "--match-head-commit", HEAD)]
    assert "Merged pull request 9" in capsys.readouterr().out
    world["pr"] = _github(mergeStateStatus="BEHIND")             # main does not require an up-to-date branch
    assert merge.main(["9"]) == 0


@pytest.mark.parametrize("args", [[], ["9", "10"], ["9 --admin"], ["-R"], ["someorg/repo#9"], ["0"], ["9;ls"],
                                  ["https://github.com/someorg/repo/pull/9"], ["$(whoami)"]])
def test_it_takes_a_pull_request_number_and_nothing_else(world, args):
    assert merge.main(args) != 0
    assert not _merged(world)


@pytest.mark.parametrize(("change", "why"), [
    ({"origin": "https://github.com/someorg/work.git"}, "not a clone"),
    ({"origin": ""}, "not a clone"),
    ({"pr": None}, "could not be asked"),
    ({"pr": "not json"}, "could not be read"),
    ({"pr": _github(state="MERGED")}, "not open"),
    ({"pr": _github(isDraft=True)}, "draft"),
    ({"pr": _github(baseRefName="release")}, "not main"),
    ({"pr": _github(mergeStateStatus="BLOCKED")}, "BLOCKED"),
    ({"pr": _github(mergeStateStatus="UNKNOWN")}, "UNKNOWN"),
    ({"pr": _github(mergeStateStatus="DIRTY")}, "DIRTY"),
    ({"pr": _github({"windows-latest": ["SUCCESS"], "macos-latest": [None]})}, "macos-latest check has not passed"),
    ({"pr": _github({"windows-latest": ["FAILURE"], "macos-latest": ["SUCCESS"]})}, "windows-latest check has not passed"),
    ({"pr": _github({"windows-latest": ["SUCCESS"]})}, "macos-latest check has not run"),
    # a second run with the same name cannot hide a failed one
    ({"pr": _github({"windows-latest": ["SUCCESS", "FAILURE"], "macos-latest": ["SUCCESS"]})}, "has not passed"),
    ({"pushed": "0ld0000"}, "not the one this computer last pushed"),    # GitHub behind a push from here
    ({"pushed": ""}, "not the one this computer last pushed"),           # never pushed from here
])
def test_anything_it_cannot_confirm_stops_the_merge(world, capsys, change, why):
    world.update(change)
    assert merge.main(["9"]) == 1
    assert not _merged(world)
    out = capsys.readouterr().out
    assert "Not merging pull request 9" in out and why in out


def test_a_merge_github_refuses_is_reported_not_hidden(world, capsys):
    world["merge"] = (1, "Head branch was modified. Review and try the merge again.")
    assert merge.main(["9"]) == 1
    assert "did not merge" in capsys.readouterr().out


def test_a_merge_that_went_through_but_left_the_local_branch_is_reported_as_merged(world, capsys):
    world["merge"] = (1, "failed to delete local branch my-change")
    world["after"] = "MERGED"
    assert merge.main(["9"]) == 0
    assert "Merged pull request 9" in capsys.readouterr().out
