import pytest

from app.services.room_comment_rules import (
    CommentProblem, clean_comment_text, validate_anchor,
    verify_comment_action, verify_reply_capacity, verify_thread_capacity,
)


def test_text_cleaned_and_unicode_preserved():
    assert clean_comment_text('  বাংলা comment!  ') == 'বাংলা comment!'


@pytest.mark.parametrize('value', ['', ' ', 'a' * 1001])
def test_invalid_comment_size(value):
    with pytest.raises(CommentProblem) as result:
        clean_comment_text(value)
    assert result.value.status == 422


def test_thread_limit():
    verify_thread_capacity(299)
    with pytest.raises(CommentProblem) as result:
        verify_thread_capacity(300)
    assert result.value.status == 409


def test_reply_limit():
    verify_reply_capacity(49)
    with pytest.raises(CommentProblem) as result:
        verify_reply_capacity(50)
    assert result.value.status == 409


def test_comment_permissions():
    verify_comment_action(2, 1, 1)
    verify_comment_action(2, 1, 2)
    with pytest.raises(CommentProblem) as result:
        verify_comment_action(2, 1, 3)
    assert result.value.status == 403


def test_line_anchor_validation():
    validate_anchor('file-1', 2, 'base64anchor', 'return 10')
    with pytest.raises(CommentProblem):
        validate_anchor('file-1', 0, 'base64anchor', '')
    with pytest.raises(CommentProblem):
        validate_anchor('file-1', 2, '', '')
