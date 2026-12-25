import json

import pytest

from src.config.projects import (
    find_project,
    hash_key,
    new_key,
    read_projects,
    with_the_first,
)


def text_of(*projects):
    return json.dumps(
        [{"id": id, "keys_sha256": [hash_key(key)]} for id, key in projects]
    )


def test_each_key_is_of_one_project():
    projects = read_projects(text_of(("one", "a"), ("two", "b")))
    assert find_project(projects, "b").id == "two"
    assert find_project(projects, "c") is None
    assert find_project(projects, hash_key("a")) is None


@pytest.mark.parametrize(
    "text",
    [
        "{}",
        "[{}]",
        text_of(("one", "a"), ("one", "b")),
        text_of(("one", "a"), ("two", "a")),
        '[{"id": "one", "keys_sha256": ["my-secret"]}]',
    ],
)
def test_wrong_settings_are_refused_without_showing_them(text):
    with pytest.raises(ValueError) as error:
        read_projects(text)
    assert "my-secret" not in str(error.value)


def test_edgesimpy_goes_on_with_the_key_it_had():
    alone = with_the_first([], "old", 7)
    assert find_project(alone, "old").rules.starting_credits == 7
    both = with_the_first(read_projects(text_of(("gestao", "g"))), "old", 7)
    assert find_project(both, "old").id == "edgesimpy"
    assert find_project(both, "g").id == "gestao"
    changing = with_the_first(read_projects(text_of(("edgesimpy", "new"))), "old", 7)
    assert find_project(changing, "old") is find_project(changing, "new")
    assert with_the_first([], "", 7) == []


def test_keys_are_long():
    assert len(new_key()) > 40
