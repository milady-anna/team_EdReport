import asyncio
import json
import unittest
from collections import Counter
from unittest.mock import patch

import engine
from models import GenerateRequest, Settings, Topic


TOPIC = Topic(id="letters", title="Алфавит", grade=5)


def request(kind, task_types, task_count, *, variant_count=1):
    return GenerateRequest(
        settings=Settings(
            subject="russian", grade=5, topic_ids=[TOPIC.id], kind=kind, difficulty="easy",
            task_count=task_count, task_types=task_types, variant_count=variant_count,
        ),
        topics=[TOPIC],
    )


def response(task_type, text):
    options = ["а", "б", "в"] if task_type == "choice" else []
    return {
        "type": task_type, "prompt": text, "example": "", "hint": "",
        "options": options, "answer": "а", "explanation": "Это первая буква алфавита.",
    }


class RecordingProvider:
    def __init__(self, case, make_task):
        self.case = case
        self.make_task = make_task
        self.calls = Counter()

    async def complete(self, _system, prompt, _max_tokens, schema):
        if schema["title"] == "TheoryPayload":
            return {"sections": [{
                "title": TOPIC.title,
                "body": "Алфавит — буквы языка в установленном порядке.",
                "rules": [
                    {"text": "У букв постоянный порядок.", "example": "а, б, в"},
                    {"text": "Порядок нужен для словарей.", "example": "арбуз, банан"},
                ],
                "examples": [
                    {"text": "г, д", "explanation": "Буква г стоит перед д."},
                    {"text": "е, ё", "explanation": "Буква е стоит перед ё."},
                    {"text": "ж, з", "explanation": "Буква ж стоит перед з."},
                ],
                "tables": [{"title": "Порядок", "headers": ["Буква", "Место"], "rows": [["а", "первое"]]}],
            }]}
        if schema["title"] == "LessonFindings":
            return {"findings": []}

        payload = prompt.split("\n\nВходные данные JSON:\n", 1)[1]
        data, _ = json.JSONDecoder().raw_decode(payload)
        self.case.assertEqual(schema["title"], "TaskPayload")
        self.case.assertEqual(len(data["plan"]), 1)
        task_type = data["plan"][0]["type"]
        items = schema["properties"]["tasks"]
        self.case.assertEqual((items["minItems"], items["maxItems"]), (1, 1))
        self.case.assertEqual(schema["$defs"]["Task"]["properties"]["type"]["enum"], [task_type])
        self.case.assertEqual(len(data["task_numbers"]), 1)
        slot = (data["kind"], data.get("variant_number"), data["task_numbers"][0])
        self.calls[slot] += 1
        await asyncio.sleep(0)
        return {"tasks": [self.make_task(slot, self.calls[slot], task_type)]}


class TaskGenerationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(engine, "_source_lookup", return_value={engine._topic_key(TOPIC): []}))
        self.review_enabled = self.enterContext(patch.object(engine, "_quality_review_enabled", return_value=False))

    async def test_only_wrong_type_and_duplicate_slots_are_retried(self):
        def make_task(slot, attempt, task_type):
            position = slot[2]
            if attempt == 1 and position == 2:
                return response("short", "Задание с неверным форматом")
            if attempt == 1 and position == 3:
                return response(task_type, "ЗАДАНИЕ   1")
            return response(task_type, f"Задание {position}")

        provider = RecordingProvider(self, make_task)
        material = await engine.generate(provider, request("practice", ["short", "choice"], 4))

        self.assertEqual(
            provider.calls,
            {("practice", None, 1): 1, ("practice", None, 2): 2, ("practice", None, 3): 2, ("practice", None, 4): 1},
        )
        self.assertEqual([task.prompt for task in material.practice], [f"Задание {index}" for index in range(1, 5)])
        self.assertEqual([task.type for task in material.practice], ["short", "choice", "short", "choice"])

    async def test_parallel_materials_and_variants_share_duplicate_check(self):
        def make_task(slot, attempt, task_type):
            kind, variant, _ = slot
            text = "Один и тот же вопрос" if attempt == 1 else f"Другой вопрос {kind} {variant}"
            return response(task_type, text)

        practice_provider = RecordingProvider(self, make_task)
        independent_provider = RecordingProvider(self, make_task)
        practice, independent = await engine.generate_routed_materials([
            (practice_provider, request("practice", ["short"], 1)),
            (independent_provider, request("independent", ["short"], 1, variant_count=2)),
        ])

        tasks = [*practice.practice, *independent.practice]
        tasks.extend(task for variant in independent.works[0].variants for task in variant.tasks)
        self.assertEqual(len(tasks), 4)
        self.assertEqual(len({task.prompt for task in tasks}), 4)
        self.assertCountEqual([*practice_provider.calls.values(), *independent_provider.calls.values()], [1, 2, 2, 2])

    async def test_quality_review_keeps_original_if_repair_would_create_duplicate(self):
        self.review_enabled.return_value = True
        prefix = "Укажите существительное мужского рода"
        word_groups = (["тюль", "вуаль", "окно"], ["стол", "соль", "панно"])
        originals = [f"{prefix}: {', '.join(group)}." for group in word_groups]

        def make_task(slot, _attempt, task_type):
            index = slot[2] - 1
            options = word_groups[index]
            return {**response(task_type, originals[index]), "options": options, "answer": options[0]}

        provider = RecordingProvider(self, make_task)
        material = await engine.generate(provider, request("practice", ["choice"], 2))

        prompts = [task.prompt for task in material.practice]
        self.assertIn(f"{prefix}.", prompts)
        self.assertEqual(len(set(prompts).intersection(originals)), 1)
        self.assertEqual(material.quality_review.checked_tasks, 2)
        self.assertEqual(material.quality_review.corrected, 1)
        self.assertTrue(material.quality_review.issues)
        self.assertEqual(sum(provider.calls.values()), 2)


if __name__ == "__main__":
    unittest.main()
