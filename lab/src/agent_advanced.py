from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from config import LabConfig, load_config
from memory_store import (
    CompactMemoryManager, UserProfileStore, estimate_tokens,
    extract_profile_updates, facts_from_messages, offline_response,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Offline agent combining per-user profiles, summary and recent messages."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self._thread_keys: dict[str, set[str]] = {}
        self.langchain_agent = None

    def _key(self, user_id: str, thread_id: str) -> str:
        return json.dumps([user_id, thread_id], ensure_ascii=False)

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return sum(self.thread_tokens.get(key, 0) for key in self._thread_keys.get(thread_id, ()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(self.thread_prompt_tokens.get(key, 0) for key in self._thread_keys.get(thread_id, ()))

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self._thread_keys.get(thread_id, ()))

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        # Validate even when this turn has no facts to write.
        self.profile_store.path_for(user_id)
        updates = extract_profile_updates(message)
        self.profile_store.upsert_facts(user_id, updates)
        key = self._key(user_id, thread_id)
        self._thread_keys.setdefault(thread_id, set()).add(key)
        self.compact_memory.append(key, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        response = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(key, "assistant", response)
        self.thread_tokens[key] = self.thread_tokens.get(key, 0) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[key] = self.thread_prompt_tokens.get(key, 0) + prompt_tokens
        return {"response": response, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(self._key(user_id, thread_id))
        return (
            estimate_tokens(self.profile_store.read_text(user_id))
            + estimate_tokens(context["summary"])
            + sum(estimate_tokens(item["content"]) for item in context["messages"])
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        context = self.compact_memory.context(self._key(user_id, thread_id))
        messages = [{"role": "summary", "content": context["summary"]}, *context["messages"]]
        facts = facts_from_messages(messages)
        # A correction in another thread can supersede this thread's older summary.
        facts.update(self.profile_store.facts(user_id))
        return offline_response(message, facts)

    def _maybe_build_langchain_agent(self):
        """Optional live mode is outside the implemented offline checkpoints."""
        raise NotImplementedError("Live mode is not implemented; use the offline core.")
