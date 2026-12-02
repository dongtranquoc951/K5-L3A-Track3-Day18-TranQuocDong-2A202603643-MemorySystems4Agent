from __future__ import annotations

from dataclasses import dataclass, replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import unicodedata

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    """Load the original data; expected answers stay exclusively in scoring."""
    conversations = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(conversations, list):
        raise ValueError("Conversations must be a JSON list.")
    return conversations


def recall_points(answer: str, expected: list[str]) -> float:
    if not expected:
        return 0.0
    normalized = unicodedata.normalize("NFC", answer).casefold()
    hits = sum(unicodedata.normalize("NFC", fact).casefold() in normalized for fact in expected)
    return 1.0 if hits == len(expected) else (0.5 if hits else 0.0)


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """4 * recall + 1 for a nonempty answer of at most 120 whitespace words.

    A readable wrong answer can receive 1/5. This is not a semantic LLM judge
    and does not detect contradictory facts; correction tests do that separately.
    """
    if not answer.strip():
        return 0.0
    concise = float(len(answer.split()) <= 120)
    return 4.0 * recall_points(answer, expected) + concise


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {conversation["user_id"] for conversation in conversations}
    memory_before = sum(agent.memory_file_size(user) for user in users)
    threads: set[str] = set()
    recalls: list[float] = []
    qualities: list[float] = []
    for index, conversation in enumerate(conversations):
        user_id = conversation["user_id"]
        train_thread = f"train:{index}:{conversation['id']}"
        threads.add(train_thread)
        for message in conversation["turns"]:
            agent.reply(user_id, train_thread, message)
        # Recall immediately, before any later conversation can teach an answer.
        for question_index, question in enumerate(conversation.get("recall_questions", [])):
            recall_thread = f"recall:{index}:{question_index}"
            threads.add(recall_thread)
            answer = agent.reply(user_id, recall_thread, question["question"])["response"]
            expected = question["expected_contains"]
            recalls.append(recall_points(answer, expected))
            qualities.append(heuristic_quality(answer, expected))
    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=sum(recalls) / len(recalls) if recalls else 0.0,
        response_quality=sum(qualities) / len(qualities) if qualities else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user) for user in users) - memory_before,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    headers = ["Agent", "Agent tokens only", "Prompt tokens processed", "Cross-session recall",
               "Response quality", "Memory growth (bytes)", "Compactions"]
    lines = ["| " + " | ".join(headers) + " |",
             "| " + " | ".join(["---"] + ["---:"] * 6) + " |"]
    for row in rows:
        values = [row.agent_name, str(row.agent_tokens_only), str(row.prompt_tokens_processed),
                  f"{row.recall_score:.4f}", f"{row.response_quality:.4f}",
                  str(row.memory_growth_bytes), str(row.compactions)]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def main() -> None:
    config = load_config(Path(__file__).resolve().parents[2])
    suites = [
        ("Standard benchmark", "conversations.json"),
        ("Long-context stress benchmark", "advanced_long_context.json"),
    ]
    for title, filename in suites:
        conversations = load_conversations(config.data_dir / filename)
        # The suite and each agent have new state; real profiles are never removed.
        with TemporaryDirectory(prefix="day18-memory-") as temporary:
            rows = []
            for name, agent_class in [("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)]:
                isolated = replace(config, state_dir=Path(temporary) / name, live_mode=False)
                agent = agent_class(isolated, force_offline=True)
                rows.append(run_agent_benchmark(name, agent, conversations, isolated))
            turns = sum(len(conversation["turns"]) for conversation in conversations)
            questions = sum(len(conversation.get("recall_questions", [])) for conversation in conversations)
            print(f"\n## {title}")
            print(f"{len(conversations)} conversations / {turns} training turns / {questions} recall questions\n")
            print(format_rows(rows))


if __name__ == "__main__":
    main()
