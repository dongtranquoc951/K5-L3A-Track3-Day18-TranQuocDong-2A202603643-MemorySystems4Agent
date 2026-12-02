from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import unicodedata

import pytest

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import (
    CompactMemoryManager, UserProfileStore, estimate_tokens, extract_profile_updates,
)


def make_config(tmp_path: Path):
    """Local state and small thresholds, independent of external credentials."""
    return replace(
        load_config(tmp_path), state_dir=tmp_path / "isolated",
        compact_threshold_tokens=80, compact_keep_messages=2, live_mode=False,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    assert store.read_text("Reader") == ""
    assert store.file_size("Reader") == 0
    content = "Nơi ở: Bến Tre; ví dụ cũ: Bến Tre.\n"
    path = store.write_text("Reader", content)
    store.write_text("reader", "Hồ sơ người khác.")
    assert path != store.path_for("reader")
    assert path.is_relative_to(store.root_dir.resolve())
    assert store.edit_text("Reader", "Bến Tre", "Bảo Lộc")
    expected = "Nơi ở: Bảo Lộc; ví dụ cũ: Bến Tre.\n"
    assert store.read_text("Reader") == expected
    assert not store.edit_text("Reader", "không tồn tại", "khác")
    assert store.read_text("reader") == "Hồ sơ người khác."
    assert UserProfileStore(store.root_dir).read_text("Reader") == expected
    assert store.file_size("Reader") == len(expected.encode("utf-8"))


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manager = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    manager.append("long", "user", "Mình tên là Khánh Vy.")
    for index in range(12):
        manager.append("long", "user", ("Trao đổi về hệ thống hàng đợi. " * 20) + str(index))
    recent = [{"role": "user", "content": "Message cuối một"},
              {"role": "assistant", "content": "Message cuối hai"}]
    for item in recent:
        manager.append("long", item["role"], item["content"])
    context = manager.context("long")
    assert context["messages"] == recent
    assert "Khánh Vy" in context["summary"]
    assert manager.compaction_count("long") >= 2
    assert estimate_tokens(context["summary"]) < estimate_tokens("Trao đổi về hệ thống hàng đợi. " * 240)
    assert manager.context("other") == {"messages": [], "summary": "", "compactions": 0}
    # A caller cannot mutate internal history through context().
    context["messages"][0]["content"] = "sửa bên ngoài"
    assert manager.context("long")["messages"] == recent


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    teaching = "Mình tên là Khánh Vy. Mình đang sống ở Bến Tre."
    for agent in (baseline, advanced):
        agent.reply("learner", "same", teaching)
        assert "Khánh Vy" in agent.reply("learner", "same", "Mình tên gì?")["response"]
    assert "Khánh Vy" not in baseline.reply("learner", "fresh", "Mình tên gì?")["response"]
    restarted = AdvancedAgent(config, force_offline=True)
    answer = restarted.reply("learner", "fresh", "Tên mình và nơi mình sống là gì?")["response"]
    assert "Khánh Vy" in answer and "Bến Tre" in answer
    assert baseline.memory_file_size("learner") == 0
    assert restarted.memory_file_size("learner") > 0


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for index in range(24):
        text = ("Bàn về vận hành hàng đợi và đo độ trễ xử lý. " * 18) + str(index)
        baseline.reply("learner", "long", text)
        advanced.reply("learner", "long", text)
    assert advanced.compaction_count("long") > 0
    assert baseline.compaction_count("long") == 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")
    assert advanced.token_usage("long") == baseline.token_usage("long")


@pytest.mark.parametrize("agent_class", [BaselineAgent, AdvancedAgent])
def test_users_reusing_the_same_thread_name_are_isolated(tmp_path: Path, agent_class) -> None:
    agent = agent_class(make_config(tmp_path), force_offline=True)
    agent.reply("first", "shared", "Mình tên là Khánh Vy.")
    agent.reply("second", "shared", "Mình tên là Tú Linh.")
    first = agent.reply("first", "shared", "Mình tên gì?")["response"]
    second = agent.reply("second", "shared", "Mình tên gì?")["response"]
    assert "Khánh Vy" in first and "Tú Linh" not in first
    assert "Tú Linh" in second and "Khánh Vy" not in second


def test_correction_and_recall_without_question_mark(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    agent.reply("learner", "learn", "Mình tên là Khánh Vy. Mình ở Bến Tre. Mình làm data analyst.")
    agent.reply("learner", "learn", "Mình không còn ở Bến Tre, giờ mình chuyển sang sống ở Bảo Lộc.")
    assert agent.profile_store.facts("learner")["profession"] == "data analyst"
    before = agent.profile_store.read_text("learner")
    # Regression: this imperative used to be mistaken for a new name.
    answer = agent.reply("learner", "fresh", "Nhắc lại giúp mình tên và nơi ở hiện tại.")["response"]
    assert "Khánh Vy" in answer and "Bảo Lộc" in answer
    assert "Bến Tre" not in answer
    assert agent.profile_store.read_text("learner") == before
    agent.reply("learner", "noise", "Tokyo chỉ là nơi đi họp, mình không sống ở đó.")
    agent.reply("learner", "noise", "Designer chỉ là câu đùa, nghề của mình vẫn là data analyst.")
    answer = agent.reply("learner", "another", "Hiện tại mình làm nghề gì và ở đâu?")["response"]
    assert "data analyst" in answer and "Bảo Lộc" in answer
    assert "Tokyo" not in answer and "Designer" not in answer


@pytest.mark.parametrize("message", [
    "Mình có đang sống ở Tokyo không?",
    "Nhắc lại giúp mình tên và style trả lời mình thích.",
    "Nếu mình sống ở Tokyo thì sao.",
    "Có lẽ mình ở Tokyo.",
    "Mình không sống ở Tokyo.",
    "Mình sẽ làm designer.",
    "Mình đang làm sạch dữ liệu.",
])
def test_questions_hypotheticals_and_activities_are_not_profile_updates(message: str) -> None:
    assert extract_profile_updates(message) == {}


def test_unicode_and_values_outside_dataset() -> None:
    message = unicodedata.normalize("NFD", "Tôi tên là Ánh Nguyệt. Tôi sống ở Bảo Lộc. Tôi làm nhà thiết kế.")
    facts = extract_profile_updates(message)
    assert facts["name"] == "Ánh Nguyệt"
    assert facts["location"] == "Bảo Lộc"
    assert facts["profession"] == "nhà thiết kế"


def test_prompt_counts_current_message_once_and_includes_profile(tmp_path: Path) -> None:
    config = replace(make_config(tmp_path), compact_threshold_tokens=10000)
    agent = AdvancedAgent(config, force_offline=True)
    first = "Mình tên là Khánh Vy."
    result = agent.reply("learner", "thread", first)
    profile_tokens = estimate_tokens(agent.profile_store.read_text("learner"))
    first_prompt = profile_tokens + estimate_tokens(first)
    assert result["prompt_tokens"] == first_prompt
    second = "Mình tên gì?"
    next_result = agent.reply("learner", "thread", second)
    second_prompt = profile_tokens + estimate_tokens(first) + estimate_tokens(result["response"]) + estimate_tokens(second)
    assert next_result["prompt_tokens"] == second_prompt
    assert agent.prompt_token_usage("thread") == first_prompt + second_prompt
    assert agent.token_usage("thread") == sum(estimate_tokens(text) for text in
                                            (first, result["response"], second, next_result["response"]))


def test_persistent_correction_overrides_an_older_thread_summary(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    agent = AdvancedAgent(config, force_offline=True)
    agent.reply("learner", "old", "Mình ở Bến Tre.")
    for index in range(5):
        agent.reply("learner", "old", "Thông tin bổ sung về hàng đợi. " * 30 + str(index))
    assert agent.compaction_count("old") > 0
    agent.reply("learner", "correction", "Mình chuyển sang sống ở Bảo Lộc.")
    answer = agent.reply("learner", "old", "Mình đang ở đâu?")["response"]
    assert "Bảo Lộc" in answer and "Bến Tre" not in answer


def test_advanced_can_answer_from_summary_without_a_profile(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    key = agent._key("learner", "summary-only")
    # Seed only short-term memory to isolate summary retrieval from persistent recall.
    agent.compact_memory.append(key, "user", "Mình tên là Ánh Nguyệt.")
    for index in range(8):
        agent.compact_memory.append(key, "user", "Thông tin về thiết kế hàng đợi. " * 20 + str(index))
    assert "Ánh Nguyệt" in agent.compact_memory.context(key)["summary"]
    assert agent.profile_store.read_text("learner") == ""
    answer = agent.reply("learner", "summary-only", "Mình tên gì?")["response"]
    assert "Ánh Nguyệt" in answer
    assert agent.profile_store.read_text("learner") == ""


@pytest.mark.parametrize("identifier", ["", ".", "..", "../outside", "a\\b", "C:outside", "a\x00b"])
def test_unsafe_profile_identifiers_are_rejected(tmp_path: Path, identifier: str) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    with pytest.raises(ValueError):
        store.write_text(identifier, "outside")
