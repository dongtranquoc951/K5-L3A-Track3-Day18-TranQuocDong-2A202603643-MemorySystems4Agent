from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re

from vi_text import normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}


def estimate_tokens(text: str) -> int:
    """Shared deterministic character estimate, not a provider tokenizer."""
    return (len(text.strip()) + 3) // 4


@dataclass
class UserProfileStore:
    """UTF-8 profiles with distinct paths on case-insensitive filesystems."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if (not isinstance(user_id, str) or not user_id.strip()
                or user_id in {".", ".."}
                or any(char in user_id for char in '/\\:')
                or any(ord(char) < 32 for char in user_id)):
            raise ValueError("User ID must be a nonempty identifier, not a path.")
        root = Path(self.root_dir).resolve()
        digest = hashlib.sha256(user_id.encode("utf-8")).hexdigest()
        path = root / digest / "User.md"
        if not path.resolve().is_relative_to(root):
            raise ValueError("Profile path escapes its root directory.")
        return path

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        if not path.exists():
            return ""
        with path.open(encoding="utf-8", newline="") as stream:
            return stream.read()

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        content = self.read_text(user_id)
        if not search_text or search_text not in content:
            return False
        self.write_text(user_id, content.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.exists() else 0

    def facts(self, user_id: str) -> dict[str, str]:
        return parse_profile_facts(self.read_text(user_id))

    def upsert_facts(self, user_id: str, updates: dict[str, str]) -> None:
        """Replace named facts, preserving unrelated hand-written content."""
        if not updates:
            return
        lines = self.read_text(user_id).splitlines() or ["# Hồ sơ người dùng"]
        for key, value in updates.items():
            prefix = f"- {PROFILE_FIELDS[key]}: "
            positions = [i for i, line in enumerate(lines) if line.startswith(prefix)]
            if positions:
                lines[positions[0]] = prefix + normalize_text(value)
                for index in reversed(positions[1:]):
                    del lines[index]
            else:
                lines.append(prefix + normalize_text(value))
        self.write_text(user_id, "\n".join(lines) + "\n")


_SUBJECT = r"(?:mình|tôi|tớ|em)"
_PREFIX = r"(?:(?:hiện tại|hiện|vẫn|giờ|đang|cũng|chuyển sang|chuyển về)\s+)*"


def _value(text: str) -> str:
    """Stop before qualifications or the next clause."""
    value = re.split(
        r"[,;:.!?]|\s+(?:và|nhưng|chứ|dù|nữa|cho|vì|để|trong|mỗi|vài|hiện|đang)\b",
        text, maxsplit=1, flags=re.IGNORECASE,
    )[0].strip(" \"'“”")
    if re.match(r"^(?:gì|đâu|ai|không|đó|này|và|nhưng|thế nào|như thế nào)\b", value, re.I):
        return ""
    return value


def parse_profile_facts(text: str) -> dict[str, str]:
    """Parse Markdown fields without treating them as new user assertions."""
    labels = {label: key for key, label in PROFILE_FIELDS.items()}
    facts = {}
    for line in text.splitlines():
        label, separator, value = line.removeprefix("- ").partition(": ")
        if separator and label in labels and value.strip():
            facts[labels[label]] = value.strip()
    return facts


def extract_profile_updates(message: str) -> dict[str, str]:
    """Limited Vietnamese grammar for positive assertions, independent of datasets."""
    facts: dict[str, str] = {}
    patterns = {
        "name": [rf"\b{_SUBJECT}\s+tên\s+(?:là\s+)?(.+)",
                 rf"\btên\s+{_SUBJECT}\s+(?:là\s+)?(.+)"],
        "location": [
            rf"\b{_SUBJECT}\s+{_PREFIX}(?:(?:sống|sinh sống|cư trú)\s+)?(?:ở|tại)\s+(.+)",
            r"\bhiện(?: tại)?\s+(?:đang\s+)?(?:sống\s+)?ở\s+(.+)",
            rf"\bnơi ở(?: hiện tại)?(?: của\s+{_SUBJECT})?\s+là\s+(.+)",
            r"\bnơi ở\s+đã cập nhật từ\s+.+?\s+sang\s+(.+)",
        ],
        "profession": [
            rf"\b{_SUBJECT}\s+{_PREFIX}làm\s+(?:nghề\s+)?(?!việc\b|sạch\b|thử\b|lại\b|xong\b|bài\b|code\b)(.+)",
            rf"\bnghề(?: nghiệp)?(?: hiện tại)?(?: của\s+{_SUBJECT})?\s+(?:thì\s+)?(?:vẫn\s+)?là\s+(.+)",
            rf"\bkhông còn làm\s+.+?[,;]\s*(?:giờ|nay|hiện tại)\s+(?:{_SUBJECT}\s+)?chuyển sang\s+(?:làm\s+)?(.+)",
        ],
        "favorite_drink": [
            rf"\b(?:đồ uống|thức uống) yêu thích(?: của\s+{_SUBJECT})?\s+là\s+(.+)",
            rf"\b{_SUBJECT}\s+thích uống\s+(.+)",
        ],
        "favorite_food": [
            rf"\bmón ăn yêu thích(?: của\s+{_SUBJECT})?\s+là\s+(.+)",
            rf"\b{_SUBJECT}\s+thích ăn\s+(.+)",
        ],
        "pet": [rf"\b{_SUBJECT}\s+nuôi\s+(?:(?:một|hai|mấy)\s+)?(?:bé\s+|con\s+)?(.+)"],
    }
    for sentence in split_sentences(message):
        lower = sentence.casefold()
        if "?" in sentence or re.match(
            r"^(?:nếu|giả sử|liệu|có phải|có lẽ|có thể|nhắc lại|tóm tắt|cho mình biết|cho tôi biết)\b",
            lower,
        ):
            continue
        for key, expressions in patterns.items():
            candidates = []
            for expression in expressions:
                for match in re.finditer(expression, sentence, re.I):
                    preceding = lower[max(0, match.start() - 35):match.start()]
                    if re.search(r"(?:nếu|giả sử|đùa rằng|đừng nói|không phải)\s*$", preceding):
                        continue
                    value = _value(match.group(1))
                    if value:
                        candidates.append((match.start(), value))
            if candidates:
                facts[key] = max(candidates, key=lambda item: item[0])[1]
        if (re.search(r"trả lời|giải thích|style", lower)
                and re.search(r"muốn|thích|hãy|vẫn giữ|vẫn là", lower)):
            style = []
            if re.search(r"ngắn|\bgọn\b", lower):
                style.append("ngắn gọn")
            if "chi tiết" in lower:
                style.append("chi tiết")
            bullets = re.search(r"\b(\d+)\s+bullet", lower)
            if bullets:
                style.append(bullets.group(1) + " bullet")
            elif "bullet" in lower:
                style.append("bullet")
            if "rõ" in lower:
                style.append("rõ ý")
            if "cấu trúc" in lower:
                style.append("có cấu trúc")
            if "ví dụ" in lower:
                style.append("có ví dụ thực chiến" if "thực chiến" in lower else "có ví dụ thực tế")
            if "trade-off" in lower:
                style.append("so sánh trade-off")
            if style:
                facts["response_style"] = "; ".join(style)
        interest = re.search(
            rf"\b{_SUBJECT}\s+(?:vẫn\s+|đang\s+)?(?:thích|quan tâm(?: nhiều)?(?: đến)?|học thêm về)\s+(.+)",
            sentence, re.I,
        )
        if interest and not re.search(
            r"trả lời|giải thích|style|thích ăn|thích uống|tin này|kiểu này|hơn là|không phải", lower,
        ):
            facts["interests"] = interest.group(1).rstrip(".! ")
    return facts


def facts_from_messages(messages: list[dict[str, str]]) -> dict[str, str]:
    facts: dict[str, str] = {}
    for message in messages:
        if message["role"] == "summary":
            facts.update(parse_profile_facts(message["content"]))
        elif message["role"] == "user":
            facts.update(extract_profile_updates(message["content"]))
    return facts


def offline_response(message: str, facts: dict[str, str]) -> str:
    """Shared responder: answer requested fields without echoing guesses."""
    lower = normalize_text(message).casefold()
    intents = {
        "name": r"\btên\b",
        "location": r"ở đâu|đang ở|nơi ở|còn ở|\bsống\b|địa chỉ",
        "profession": r"nghề|công việc|làm gì",
        "response_style": r"style|trả lời|giải thích",
        "interests": r"quan tâm|sở thích|kỹ thuật chính",
        "favorite_drink": r"đồ uống|thức uống|thích uống",
        "favorite_food": r"món ăn|thích ăn",
        "pet": r"\bnuôi\b|thú cưng|con gì",
    }
    is_recall = "?" in message or bool(re.search(
        r"nhắc lại|tóm tắt|mình là ai|nhớ lại|nhớ gì|tên gì|ở đâu|nghề gì", lower,
    ))
    if not is_recall:
        return "Đã ghi nhận thông tin bạn chia sẻ."
    fields = [key for key, pattern in intents.items() if re.search(pattern, lower)]
    if re.search(r"tóm tắt|mình là ai|nhớ gì", lower):
        fields = list(PROFILE_FIELDS)
    lines = [f"{PROFILE_FIELDS[key]}: {facts[key]}" for key in fields if key in facts]
    return "; ".join(lines) + "." if lines else "Mình chưa có thông tin đó trong ngữ cảnh hiện tại."


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Retain facts and bounded topic snippets, merging earlier summaries.

    max_items limits topic notes; the small fixed fact schema is retained
    independently so repeated compaction does not evict identity facts.
    """
    if not messages:
        return ""
    facts = facts_from_messages(messages)
    notes: list[str] = []
    for message in messages:
        if message["role"] == "summary":
            candidates = [line.removeprefix("- Ghi chú: ") for line in message["content"].splitlines()
                          if line.startswith("- Ghi chú: ")]
        elif message["role"] == "user":
            candidates = split_sentences(message["content"])
        else:
            continue
        for sentence in candidates:
            if extract_profile_updates(sentence):
                continue
            words = normalize_text(sentence).split()
            snippet = " ".join(words[:22])[:140].rstrip()
            if len(snippet) < len(sentence):
                snippet += "…"
            if snippet and snippet not in notes:
                notes.append(snippet)
    lines = [f"- {PROFILE_FIELDS[key]}: {value}" for key, value in facts.items()]
    if max_items > 0:
        lines.extend(f"- Ghi chú: {note}" for note in notes[-max_items:])
    return "\n".join(lines) or "- Không có fact ổn định trong phần lịch sử cũ."


@dataclass
class CompactMemoryManager:
    """Per-thread summaries plus exact recent messages."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        if self.threshold_tokens < 1 or self.keep_messages < 1:
            raise ValueError("Threshold and number of recent messages must be positive.")
        state = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = state["messages"]
        messages.append({"role": role, "content": content})
        size = estimate_tokens(state["summary"]) + sum(estimate_tokens(item["content"]) for item in messages)
        if size > self.threshold_tokens and len(messages) > self.keep_messages:
            old = messages[:-self.keep_messages]
            if state["summary"]:
                old = [{"role": "summary", "content": state["summary"]}, *old]
            state["summary"] = summarize_messages(old)
            state["messages"] = messages[-self.keep_messages:]
            state["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        state = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {"messages": [dict(message) for message in state["messages"]],
                "summary": state["summary"], "compactions": state["compactions"]}

    def compaction_count(self, thread_id: str) -> int:
        return self.state.get(thread_id, {}).get("compactions", 0)
