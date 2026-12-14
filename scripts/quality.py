"""Local quality comparisons and preparation of teacher-approved examples."""

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from collections import defaultdict
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def lesson_scope(row, line_number):
    if not isinstance(row, dict) or set(row) != {"instruction", "input", "output"} or any(
        not isinstance(value, str) or not value.strip() for value in row.values()
    ):
        raise ValueError(f"Строка {line_number}. Нужны строки instruction, input и output.")
    context = json.loads(row["input"])
    block = json.loads(row["output"])
    if not isinstance(context, dict) or type(context.get("grade")) is not int or not 5 <= context["grade"] <= 9:
        raise ValueError(f"Строка {line_number}. Укажите класс от 5 до 9.")
    topic = context.get("topic")
    subtopics = context.get("subtopics")
    if not isinstance(topic, str) or not topic.strip() or not isinstance(subtopics, list) or not all(
        isinstance(title, str) and title.strip() for title in subtopics
    ):
        raise ValueError(f"Строка {line_number}. Нужны тема и список подтем.")
    if not isinstance(block, dict) or not all(isinstance(block.get(key), str) and block[key].strip() for key in ("title", "body")):
        raise ValueError(f"Строка {line_number}. Нужен раздел теории с названием и текстом.")
    scope = " ".join(re.findall(r"[^\W_]+", topic.casefold().replace("ё", "е"))).removesuffix(" как часть речи")
    if not scope:
        raise ValueError(f"Строка {line_number}. Название темы должно содержать слова.")
    return scope


def write_private_json(path, value):
    with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def prepare(args):
    groups = defaultdict(list)
    seen = set()
    for number, line in enumerate(args.corpus.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            row = json.loads(line)
            scope = lesson_scope(row, number)
            signature = tuple(row[key] for key in ("instruction", "input", "output"))
            if signature not in seen:
                groups[scope].append(row)
                seen.add(signature)
    if len(groups) < 2:
        raise ValueError("Для отдельной проверки нужны примеры хотя бы по двум разным основным темам.")
    ordered = sorted(groups, key=lambda scope: sha256(scope.encode()).digest())
    validation_count = min(len(ordered) - 1, max(1, round(len(ordered) * args.validation_fraction)))
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, scopes in (("train", ordered[validation_count:]), ("validation", ordered[:validation_count])):
        rows = [row for scope in scopes for row in groups[scope]]
        path = args.output / f"{name}.jsonl"
        with path.open("x", encoding="utf-8") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(f"{path} · {len(rows)} материалов из {len(scopes)} тем")


class MetricsCapture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.calls = []

    def emit(self, record):
        if hasattr(record, "gigachat_metrics"):
            self.calls.append(record.gigachat_metrics)


async def compare(args):
    sys.path.insert(0, str(ROOT / "services" / "generation"))
    from engine import generate
    from models import GenerateRequest, Settings, Subtopic, Topic
    from provider import GigaChat, ProviderError, metrics_logger
    from textbook_catalog import textbook_subtopics_for

    if args.output.exists():
        raise ValueError(f"Файл уже существует. Выберите новый путь. {args.output}")
    rows = json.loads((ROOT / "services" / "documents" / "program.json").read_text(encoding="utf-8"))["topics"]
    item = next((row for row in rows if row["grade"] == args.grade and row["title"] == args.topic), None)
    if item is None:
        raise ValueError("Выберите точное название темы из встроенной программы.")
    topic = Topic.model_validate(item)
    if args.subtopic:
        selected = next((row for row in textbook_subtopics_for(topic) if row.title == args.subtopic), None)
        if selected is None:
            raise ValueError("Выберите точное название подтемы из каталога учебника.")
        topic.subtopics = [Subtopic.from_textbook(topic.id, topic.grade, selected)]
    request = GenerateRequest(
        settings=Settings(
            subject="russian", grade=topic.grade, kind=args.kind, difficulty="medium",
            topic_ids=[topic.id], subtopic_ids={topic.id: [item.id for item in topic.subtopics]} if topic.subtopics else {},
            task_count=3, task_types=["choice", "short"],
        ),
        topics=[topic],
    )
    client = GigaChat()
    capture = MetricsCapture()
    previous_level = metrics_logger.level
    metrics_logger.addHandler(capture)
    metrics_logger.setLevel(logging.INFO)
    runs = []
    try:
        for index, temperature in enumerate(args.temperatures, start=1):
            client.temperature = temperature
            client.unsupported_schemas.clear()
            capture.calls.clear()
            started = time.monotonic()
            run = {"sample": index, "temperature": temperature}
            try:
                material = await generate(client, request)
            except ProviderError as error:
                run["error"] = str(error)
            else:
                run["material"] = material.model_dump(mode="json")
            run["elapsed_seconds"] = round(time.monotonic() - started, 2)
            run["api_calls"] = list(capture.calls)
            tokens = [call["usage"].get("total_tokens") for call in capture.calls if call["status"] == 200]
            run["total_tokens"] = sum(tokens) if tokens and None not in tokens else None
            runs.append(run)
            token_text = run["total_tokens"] if run["total_tokens"] is not None else "нет данных"
            status = run.get("error", "готово")
            print(f"Образец {index} · температура {temperature:g} · {run['elapsed_seconds']} с · токены {token_text} · {status}", flush=True)
    finally:
        metrics_logger.removeHandler(capture)
        metrics_logger.setLevel(previous_level)
        await client.close()
    args.output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private_json(args.output, {"model": client.model, "settings": request.settings.model_dump(mode="json"), "runs": runs})
    print(args.output)
    return 0 if all("material" in run for run in runs) else 1


def main():
    parser = argparse.ArgumentParser(description="Сравнить выдачу GigaChat или подготовить утверждённые примеры локально.")
    commands = parser.add_subparsers(dest="command", required=True)
    comparer = commands.add_parser("compare", help="Сгенерировать одну тему на той же модели с разными температурами.")
    comparer.add_argument("--grade", type=int, default=5)
    comparer.add_argument("--topic", required=True)
    comparer.add_argument("--subtopic")
    comparer.add_argument("--kind", choices=["theory", "practice"], default="practice")
    comparer.add_argument("--temperatures", nargs="+", type=float, default=[0.1, 0.25])
    comparer.add_argument("--output", type=Path, required=True)
    preparer = commands.add_parser("prepare", help="Сформировать локальные наборы без пересечения основных тем.")
    preparer.add_argument("corpus", type=Path)
    preparer.add_argument("--output", type=Path, required=True)
    preparer.add_argument("--validation-fraction", type=float, default=0.2)
    args = parser.parse_args()
    try:
        if args.command == "compare":
            if not all(0 <= temperature <= 2 for temperature in args.temperatures):
                parser.error("Температура должна быть от 0 до 2.")
            return asyncio.run(compare(args))
        if not 0 < args.validation_fraction < 1:
            parser.error("Доля проверки должна быть между 0 и 1.")
        prepare(args)
        return 0
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
