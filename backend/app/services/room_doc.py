"""Server-side Yjs document for one room.

The server never edits text character-by-character: clients do that, and Yjs
merges their edits. The server only
  * keeps the merged state so late joiners can catch up,
  * applies each incoming update and reports what was actually new, and
  * seeds the starter snippet / switches language (whole-document ops that must
    be serialized so two clients cannot both do them), and
  * says which files a person's update changed (edited, created, renamed,
    deleted), for the activity feed.

Pure pycrdt: no database or settings imports, so it is trivially testable.
"""
from __future__ import annotations

from pycrdt import Doc, Map, Text

EMPTY_UPDATE = b"\x00\x00"  # what get_update() returns when nothing is new

# the room's main file is the root "text"; its name depends on the language
# (the same names as FILE_NAMES in the frontend's editor/constants.js)
MAIN_FILE_NAMES = {
    "python": "main.py",
    "javascript": "main.js",
    "typescript": "main.ts",
    "java": "Main.java",
}
EDITED, FILE_CREATED, FILE_RENAMED, FILE_DELETED = "edited", "file_created", "file_renamed", "file_deleted"


class InvalidUpdate(ValueError):
    """Client sent bytes that are not a valid Yjs update."""


class RoomDoc:
    def __init__(self) -> None:
        self.doc = Doc()
        self.text: Text = self.doc.get("text", type=Text)
        self.meta: Map = self.doc.get("meta", type=Map)
        # extra files: {file id: Map(name, folderId, content: Text)}
        self.files: Map = self.doc.get("workspaceFiles", type=Map)
        self._changes: list | None = None  # set only while apply_tracked runs
        self._names: dict = {}
        self.text.observe(self._on_main_text)
        self.files.observe_deep(self._on_files)

    # ---- reading ---------------------------------------------------------
    @property
    def content(self) -> str:
        return str(self.text)

    @property
    def language(self) -> str | None:
        return self.meta.get("language")

    def full_state(self) -> bytes:
        """Everything a new client needs (an update from the empty state)."""
        return self.doc.get_update()

    # ---- writing ---------------------------------------------------------
    def apply(self, update: bytes) -> bytes:
        """Apply a client update. Returns the part that was genuinely new
        (EMPTY_UPDATE if it was a duplicate), so callers only broadcast news."""
        before = self.doc.get_state()
        try:
            self.doc.apply_update(update)
        except Exception as exc:  # pycrdt raises ValueError on garbage
            raise InvalidUpdate(str(exc)) from exc
        return self.doc.get_update(before)

    def apply_tracked(self, update: bytes) -> tuple[bytes, list[tuple]]:
        """Like apply, and also says what the update changed, for example
        [("edited", "main.py"), ("file_renamed", "a.py", "b.py")]."""
        self._names = self._file_names()  # a deleted file's name is gone after the update
        self._changes = []
        try:
            news = self.apply(update)
            changes = self._changes
        finally:
            self._changes = None
        return news, _tidy(changes)

    def _file_names(self) -> dict:
        names = {}
        for file_id, file in self.files.items():
            name = file.get("name") if isinstance(file, Map) else None
            if isinstance(name, str):
                names[file_id] = name
        return names

    def _on_main_text(self, _event) -> None:
        if self._changes is not None and self.language in MAIN_FILE_NAMES:
            self._changes.append((EDITED, MAIN_FILE_NAMES[self.language]))

    def _on_files(self, events) -> None:
        if self._changes is None:
            return
        for event in events:
            path = list(event.path)
            if not path:  # the file list itself: a file was added or removed
                for file_id, change in event.keys.items():
                    if change["action"] == "add":
                        name = self._name_of(file_id)
                        if name:
                            self._changes.append((FILE_CREATED, name, file_id))
                    elif change["action"] == "delete":
                        name = self._names.get(file_id)
                        if name:
                            self._changes.append((FILE_DELETED, name, file_id))
            elif len(path) == 1 and hasattr(event, "keys"):  # a file's own fields
                change = event.keys.get("name")
                if change and change["action"] == "update":
                    old, new = change.get("oldValue"), change.get("newValue")
                    if isinstance(old, str) and isinstance(new, str) and old != new:
                        self._changes.append((FILE_RENAMED, old, new))
                if "content" in event.keys:  # the whole text was replaced
                    name = self._name_of(path[0])
                    if name:
                        self._changes.append((EDITED, name, path[0]))
            else:  # typing inside a file: path is [file id, "content"]
                name = self._name_of(path[0]) or self._names.get(path[0])
                if name:
                    self._changes.append((EDITED, name, path[0]))

    def _name_of(self, file_id) -> str | None:
        file = self.files.get(file_id)
        name = file.get("name") if isinstance(file, Map) else None
        return name if isinstance(name, str) else None

    def seed(self, language: str, snippet: str) -> bytes:
        """Give a brand-new room its starter code. No-op if already seeded."""
        if self.language is not None:
            return EMPTY_UPDATE
        return self._change(language, snippet)

    def set_language(self, language: str, snippet: str | None = None) -> bytes:
        """Switch language. With a snippet the document is replaced by it;
        with snippet=None the code is kept and only the language changes."""
        if snippet is None:
            before = self.doc.get_state()
            self.meta["language"] = language
            return self.doc.get_update(before)
        return self._change(language, snippet)

    def _change(self, language: str, snippet: str) -> bytes:
        before = self.doc.get_state()
        with self.doc.transaction():
            self.meta["language"] = language
            del self.text[0 : len(self.text)]
            self.text.insert(0, snippet)
        return self.doc.get_update(before)

def _tidy(changes: list[tuple]) -> list[tuple]:
    """One entry per change, with the file id dropped. A file that was created
    or deleted in the same update is not also reported as edited."""
    created_or_deleted = {c[2] for c in changes if c[0] in (FILE_CREATED, FILE_DELETED)}
    out = []
    for change in changes:
        if change[0] == EDITED and len(change) == 3 and change[2] in created_or_deleted:
            continue
        short = change[:2] if change[0] != FILE_RENAMED else change
        if short not in out:
            out.append(short)
    return out
