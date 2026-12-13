"""Заглушка LLM: работает без токенов и сети.

Режимы (FAKE_LLM_MODE):
  ok            корректный JSON
  fenced        корректный JSON в блоке ```json ... ``` (как часто отвечают модели)
  retry_ok      первый ответ невалидный, второй корректный
  invalid_json  всегда невалидный ответ
  wrong_count   всегда на одно задание меньше, чем просили
  wrong_difficulty  все задания помечены как easy, независимо от плана
  error         всегда ошибка обращения к модели
"""
import json
import re

from .base import LLMError

_PLAN_RE = re.compile(r"PLAN_JSON:\s*(\[.*\])")


class FakeLLM:
    def __init__(self, mode: str = "ok"):
        self.mode = mode
        self.calls = 0

    def complete(self, system: str, user: str) -> str:
        self.calls += 1
        if self.mode == "error":
            raise LLMError("fake: сервис недоступен")
        if self.mode == "invalid_json" or (self.mode == "retry_ok" and self.calls == 1):
            return "Конечно! Вот ваши задания: {это не JSON"
        plan = json.loads(_PLAN_RE.search(user).group(1))
        if self.mode == "wrong_count":
            plan = plan[:-1]
        if self.mode == "wrong_difficulty":
            plan = [[t, "easy"] for t, _d in plan]
        payload = json.dumps({"tasks": [self._task(i, t, d) for i, (t, d) in enumerate(plan, 1)]},
                             ensure_ascii=False)
        if self.mode == "fenced":
            return f"Вот результат:\n```json\n{payload}\n```"
        return payload

    @staticmethod
    def _task(i: int, kind: str, difficulty: str) -> dict:
        task = FakeLLM._body(i, kind)
        task["difficulty"] = difficulty
        return task

    @staticmethod
    def _body(i: int, kind: str) -> dict:
        if kind == "choice":
            return {"type": "choice", "question": f"Вопрос {i}: выбери верный ответ",
                    "options": [f"вариант {i}-А", f"вариант {i}-Б", f"вариант {i}-В", f"вариант {i}-Г"],
                    "correct_index": i % 4}
        if kind == "fill_blank":
            return {"type": "fill_blank", "question": f"Вопрос {i}: вставь слово ____",
                    "answer": f"ответ{i}", "accepted_answers": [f"ответ{i}"]}
        if kind == "true_false":
            return {"type": "true_false", "question": f"Вопрос {i}: верно ли утверждение?",
                    "answer": i % 2 == 0}
        return {"type": "short_answer", "question": f"Вопрос {i}: напиши ответ",
                "answer": f"краткий{i}", "accepted_answers": [f"краткий{i}"]}
