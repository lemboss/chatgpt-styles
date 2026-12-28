import tempfile
import unittest
from pathlib import Path

from workflow.dialog_config import dialog


class DialogConfigTest(unittest.TestCase):
    """Проверяет выбор диалога по пути к классу в конфигурации."""

    def test_config_selects_gigachat_class(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text("dialog_class: workflow.gigachat_model.GigaChatDialog\n")
            result = dialog(path)
            self.assertEqual(type(result).__name__, "GigaChatDialog")

    def test_config_selects_openai_class(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text("dialog_class: workflow.demo_model.OpenAIDialog\n")
            result = dialog(path)
            self.assertEqual(type(result).__name__, "OpenAIDialog")

    def test_invalid_class_path_cannot_start_dialog(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text("dialog_class: workflow.missing.Dialog\n")
            with self.assertRaisesRegex(ValueError, "Cannot load dialog class"):
                dialog(path)

    def test_config_rejects_adapter_without_reply_method(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            path.write_text("dialog_class: workflow.demo_service.MockTools\n")
            with self.assertRaisesRegex(ValueError, "interpret and generate_reply"):
                dialog(path)
