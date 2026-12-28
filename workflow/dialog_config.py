"""Выбирает диалоговую модель по пути к классу в конфигурации."""

from importlib import import_module

import yaml


def dialog(path):
    try:
        name = yaml.safe_load(path.read_text(encoding="utf-8"))["dialog_class"]
        module, separator, symbol = name.rpartition(".")
        if not separator or not module or not symbol:
            raise ValueError("Dialog class path is incomplete")
        instance = getattr(import_module(module), symbol)()
        if not all(callable(getattr(instance, method, None)) for method in ("interpret", "generate_reply", "generate_title")):
            raise ValueError("Dialog must implement interpret and generate_reply, as well as generate_title")
        return instance
    except (AttributeError, ImportError, KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise ValueError(f"Cannot load dialog class from {path}: {error}") from error
