MAX_COMMENT_LENGTH = 1000
MAX_THREADS_PER_ROOM = 300
MAX_REPLIES_PER_THREAD = 50
MAX_ANCHOR_LENGTH = 8192
MAX_LINE_TEXT_LENGTH = 1000
MAX_FILE_ID_LENGTH = 160


class CommentProblem(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


def clean_comment_text(text: str) -> str:
    if not isinstance(text, str):
        raise CommentProblem(422, 'Comment must be text')
    cleaned = text.strip()
    if not 1 <= len(cleaned) <= MAX_COMMENT_LENGTH:
        raise CommentProblem(422, 'Comment must be 1 to 1000 characters')
    return cleaned


def validate_anchor(file_id: str, line: int, anchor: str, line_text: str) -> None:
    if not isinstance(file_id, str) or not 1 <= len(file_id) <= MAX_FILE_ID_LENGTH:
        raise CommentProblem(422, 'Invalid file ID')
    if not isinstance(line, int) or isinstance(line, bool) or line < 1:
        raise CommentProblem(422, 'Invalid line number')
    if not isinstance(anchor, str) or not 1 <= len(anchor) <= MAX_ANCHOR_LENGTH:
        raise CommentProblem(422, 'Invalid Yjs line anchor')
    if not isinstance(line_text, str) or len(line_text) > MAX_LINE_TEXT_LENGTH:
        raise CommentProblem(422, 'Line text is too long')


def verify_thread_capacity(count: int) -> None:
    if count >= MAX_THREADS_PER_ROOM:
        raise CommentProblem(409, 'Room has reached the 300 comment-thread limit')


def verify_reply_capacity(count: int) -> None:
    if count >= MAX_REPLIES_PER_THREAD:
        raise CommentProblem(409, 'This thread has reached the 50 reply limit')


def verify_comment_action(author_id: int, owner_id: int, actor_id: int) -> None:
    if actor_id not in (author_id, owner_id):
        raise CommentProblem(403, 'Only the author or room owner can change this comment')
