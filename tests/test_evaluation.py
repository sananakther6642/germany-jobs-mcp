"""Tests for the evaluation scripts: sampling, labelling and scoring (synthetic ads)."""

import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collect = load("collect_eval_ads")
label = load("label")
evaluate = load("evaluate")


def pool():
    return [
        {
            "id": f"{source}:c{n}:{lang}",
            "source": source,
            "company": f"Company {n // 5}",
            "title": f"Role {source} {lang} {n}",
            "language": lang,
            "text": "text",
        }
        for source in ("boards", "arbeitnow")
        for lang in ("en", "de")
        for n in range(500)
    ]


def test_sample_is_stratified_split_and_capped_per_company():
    ads = collect.sample(pool(), seed=1)
    assert len(ads) == 120
    assert Counter((a["source"], a["language"]) for a in ads) == {
        ("boards", "en"): 40,
        ("arbeitnow", "en"): 40,
        ("boards", "de"): 20,
        ("arbeitnow", "de"): 20,
    }
    assert max(Counter(a["company"] for a in ads).values()) <= 3
    assert Counter(a["split"] for a in ads) == {"dev": 40, "test": 80}


def test_sample_is_repeatable_and_ignores_input_order():
    assert collect.sample(pool(), seed=1) == collect.sample(pool()[::-1], seed=1)
    assert collect.sample(pool(), seed=1) != collect.sample(pool(), seed=2)


def test_sample_takes_one_copy_of_a_job_posted_twice():
    ad = pool()[0]
    twice = [ad, ad | {"id": "arbeitnow:x:y", "source": "arbeitnow"}]
    assert len(collect.sample(twice, seed=1)) == 1


def test_label_saves_each_answer_and_resumes(tmp_path):
    ads = [{"id": f"a{n}", "company": "C", "title": "T", "language": "en", "text": "body"} for n in range(3)]
    path = tmp_path / "labels.json"
    shown = []
    answers = iter(["r", "bad", "n", "q"])
    label.run(ads, path, ask=lambda prompt: next(answers), show=shown.append)
    assert json.loads(path.read_text()) == {"a0": "required", "a1": "not_required"}
    label.run(ads, path, ask=lambda prompt: "u", show=shown.append)
    assert json.loads(path.read_text())["a2"] == "unclear"


def test_label_back_corrects_the_previous_answer(tmp_path):
    ads = [{"id": f"a{n}", "company": "C", "title": "T", "language": "en", "text": "body"} for n in range(2)]
    answers = iter(["r", "b", "n", "r"])
    label.run(ads, tmp_path / "labels.json", ask=lambda p: next(answers), show=lambda s: None)
    assert json.loads((tmp_path / "labels.json").read_text()) == {"a0": "not_required", "a1": "required"}


def test_labelling_never_shows_detector_output_or_split(tmp_path):
    ads = [{"id": "a0", "company": "C", "title": "T", "language": "en", "split": "test", "text": "German is required."}]
    shown = []
    label.run(ads, tmp_path / "labels.json", ask=lambda p: "q", show=shown.append)
    screen = "\n".join(shown).lower()
    assert "split" not in screen and "detector" not in screen and "test" not in screen


def test_score_counts_and_leaves_unclear_out():
    ads = [
        {"id": "tp", "text": "German is required."},
        {"id": "fp", "text": "Fluent German is required."},
        {"id": "fn", "text": "Nothing here."},
        {"id": "tn", "text": "English only."},
        {"id": "u", "text": "German is required."},
    ]
    labels = {"tp": "required", "fp": "not_required", "fn": "required", "tn": "not_required", "u": "unclear"}
    result = evaluate.score(ads, labels)
    assert result["counts"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1, "unclear": 1}
    assert result["precision"] == 0.5
    assert result["recall"] == 0.5
    assert sorted(d["id"] for d in result["disagreements"]) == ["fn", "fp"]


def test_score_without_positives_has_no_precision():
    result = evaluate.score([{"id": "a", "text": "x"}], {"a": "not_required"})
    assert result["precision"] is None and result["recall"] is None


def test_unlabelled_ads_stop_the_scoring():
    with pytest.raises(SystemExit, match="1 ad"):
        evaluate.score([{"id": "a", "text": "x"}], {})


def test_a_second_round_leaves_out_the_ads_already_sampled():
    first = collect.sample(pool(), seed=1)
    second = collect.sample(pool(), seed=2, quota={("boards", "en"): 10}, dev=0, used=first)
    assert len(second) == 10 and {a["split"] for a in second} == {"test"}
    assert not {a["id"] for a in first} & {a["id"] for a in second}


def test_fit_sample_takes_open_english_ads_with_a_wanted_title():
    def ad(n, title, language="en", company="C"):
        return {"id": str(n), "source": "boards", "company": f"{company}{n}", "title": title, "language": language}

    ads = [ad(1, "Test Engineer"), ad(2, "Senior Test Engineer"), ad(3, "Test Engineer", "de"), ad(4, "Chef")]
    assert [a["id"] for a in collect.fit_sample(ads, ["test"], used=[])] == ["1"]


def test_fit_answers_are_recorded(tmp_path):
    ads = [{"id": "a", "title": "t", "company": "c", "text": "x"}]
    answers = iter(["x", "m"])
    path = tmp_path / "fit.json"
    label.run(ads, path, lambda _: next(answers), lambda _: None, label.FIT_ANSWERS, label.FIT_PROMPT)
    assert json.loads(path.read_text()) == {"a": "maybe"}


def test_precision_at_10_counts_what_the_best_scores_were_labelled(tmp_path, monkeypatch):
    profile = tmp_path / "profile.toml"
    profile.write_text('skills = ["python"]\nroles = []\n')
    monkeypatch.setenv("GERMAN_JOBS_PROFILE", str(profile))
    # 10 ads that ask for the one skill, 10 that ask for another
    ads = [
        {"id": f"{n:02}", "title": "Engineer", "company": "c", "text": "python" if n < 10 else "java"}
        for n in range(20)
    ]
    labels = {a["id"]: "no" for a in ads} | {f"{n:02}": "apply" for n in range(6)} | {"07": "maybe"}
    result = evaluate.fit_precision(ads, labels)
    assert result == {"k": 10, "ads": 20, "apply": 0.6, "apply_or_maybe": 0.7, "apply_among_all": 0.3}


def test_precision_at_10_needs_every_label_and_a_profile(monkeypatch):
    ads = [{"id": "a", "title": "t", "company": "c", "text": "x"}]
    with pytest.raises(SystemExit, match="not labelled"):
        evaluate.fit_precision(ads, {})
    monkeypatch.delenv("GERMAN_JOBS_PROFILE", raising=False)
    with pytest.raises(SystemExit, match="GERMAN_JOBS_PROFILE"):
        evaluate.fit_precision(ads, {"a": "no"})
