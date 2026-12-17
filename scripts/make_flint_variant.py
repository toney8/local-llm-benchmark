"""Flint variant whose chat template opens <think> itself, so oMLX can apply the thinking limit.

oMLX enforces thinking_budget only when the prompt ends with <think>. Flint's template leaves that tag
to the model. Weights are symlinks; the downloaded model is not changed.

  uv run python scripts/make_flint_variant.py [lmstudio-community/flint-v1.1-MLX-4bit | RecursiveSI/flint-v1.1-int4]
"""
import sys
from pathlib import Path

MODELS = Path.home() / ".omlx/models"
SOURCE = MODELS / (sys.argv[1] if len(sys.argv) > 1 else "lmstudio-community/flint-v1.1-MLX-4bit")
TARGET = MODELS / "llm-bench" / f"{SOURCE.name}-think"
END = "{%- if add_generation_prompt -%}\n<|assistant|>\n{%- endif -%}"

template = (SOURCE / "chat_template.jinja").read_text(encoding="utf-8")
if template.count(END) != 1:
    raise SystemExit("unexpected chat template; not touching anything")
TARGET.mkdir(parents=True, exist_ok=True)
for f in SOURCE.iterdir():
    link = TARGET / f.name
    if f.is_file() and f.name != "chat_template.jinja" and not link.exists():
        link.symlink_to(f)
(TARGET / "chat_template.jinja").write_text(
    template.replace(END, "{%- if add_generation_prompt -%}\n<|assistant|><think>\n{%- endif -%}"), encoding="utf-8")
print("created", TARGET)
