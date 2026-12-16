"""Датасет для дистилляции: «задача + история + экран → JSON-действие» из логов бенчмарка с DeepSeek.

    python -m train.export_dataset                       # все прогоны в logs/bench → train/data/dataset.jsonl

Берём только запуски, где успех подтвердила проверка бенчмарка (а не одни слова агента), и только шаги без ошибок.
Промпт собирается так же, как его видит модель в agent/brain.py (режим «только дерево UI»: маленькая модель
текстовая), чтобы после дообучения она получала ровно знакомый формат.
"""
import json
import random
import sys
from pathlib import Path

from agent.brain import SYSTEM_PROMPT
from agent.config import ROOT

OUT = ROOT / "train" / "data"


def user_prompt(task: str, history: list[str], screen: str) -> str:
    # то же, что Brain.decide без картинки и без подсказки из памяти
    return "\n\n".join([f"Задача: {task}", "Прошлые шаги:\n" + ("\n".join(history[-10:]) or "(это первый шаг)"),
                        "Текущий экран:\n" + screen, "Твой следующий шаг — один JSON-объект:"])


def runs_with_verdict(bench: Path):
    """Пары (папка запуска, проверенный успех). Запуски и строки results.jsonl идут в одном порядке."""
    rows = [json.loads(line) for line in (bench / "results.jsonl").read_text("utf-8").splitlines() if line.strip()]
    dirs = sorted(d for d in (bench / "runs").iterdir() if (d / "steps.jsonl").exists())
    if len(rows) != len(dirs):
        print(f"  {bench.name}: {len(rows)} результатов, но {len(dirs)} папок — пропускаю", file=sys.stderr)
        return
    for d, row in zip(dirs, rows):
        yield d, row


def examples_from_run(run: Path, task: str):
    history, out = [], []
    for line in (run / "steps.jsonl").read_text("utf-8").splitlines():
        r = json.loads(line)
        a, outcome = r.get("action", {}), r.get("outcome", "")
        if a.get("action") == "replay":  # шаги, повторённые памятью без модели, учить нечему
            history.append(f"{r['step']}. [повтор навыка] {r.get('replay')} → {outcome}")
            continue
        screen = f"Приложение: {r.get('package') or 'неизвестно'}\n" + (
            "\n".join(e[0] for e in r.get("elements", [])) or "(дерево UI пустое)")
        good = a.get("action") not in (None, "invalid") and not outcome.startswith(("ошибка", "человек запретил"))
        if good:
            target = {"thought": a.get("thought", "")} | {k: v for k, v in a.items() if k != "thought"}
            out.append({"messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                     {"role": "user", "content": user_prompt(task, history, screen)},
                                     {"role": "assistant", "content": json.dumps(target, ensure_ascii=False)}]})
        short = {k: v for k, v in a.items() if k != "thought"}
        history.append(f"{r['step']}. {str(a.get('thought', ''))[:200]} → {json.dumps(short, ensure_ascii=False)} → {outcome}")
    return out


# Эти задачи целиком уходят в тест: проверять модель надо на задачах, которых она не видела при обучении,
# а не на соседних шагах тех же задач
HOLDOUT = ("calc_pct", "dnd_off", "location_off")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    train, test, runs = [], [], 0
    for bench in sorted((ROOT / "logs" / "bench").iterdir()):
        if not (bench / "results.jsonl").exists() or not (bench / "runs").exists():
            continue
        for run, row in runs_with_verdict(bench):
            if row["success"]:
                ex = examples_from_run(run, json.loads((run / "result.json").read_text("utf-8"))["task"])
                (test if row["id"] in HOLDOUT else train).extend(ex)
                runs += 1
    random.Random(42).shuffle(train)
    for name, data in (("dataset.jsonl", train), ("dataset_test.jsonl", test)):
        with open(OUT / name, "w", encoding="utf-8") as f:
            for e in data:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    chars = sum(len(m["content"]) for e in train for m in e["messages"])
    print(f"успешных запусков: {runs}; примеров для обучения: {len(train)} (~{chars / 3 / 1e6:.1f} млн токенов), "
          f"для проверки: {len(test)} (задачи {', '.join(HOLDOUT)})")
    print(f"готово: {OUT}")


if __name__ == "__main__":
    main()
