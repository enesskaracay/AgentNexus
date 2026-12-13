import pytest

from taskflow.api import create_task


def test_creates_an_open_task_with_normalized_title():
    task = create_task("  Ship the update  ")
    assert task["title"] == "Ship the update"
    assert task["status"] == "open"


def test_rejects_blank_titles():
    with pytest.raises(ValueError, match="title cannot be blank"):
        create_task("   ")
