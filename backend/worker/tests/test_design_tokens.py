"""R75: emails and PDFs take sizes, colours and radii from shared/design_tokens.py (generated from packages/ui/tokens.js),
never from a literal in the template. The same rule the web and the apps have as lint (bhojango/no-raw-font-size)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    "worker/app/services/messages.py",
    "core_api/modules/identity/service/mailer.py",
    "core_api/modules/orders/service/receipt.py",
    "core_api/modules/finance/service/commission_invoice.py",
]
RAW = [
    (re.compile(r"font-size\s*:\s*\d"), "a literal CSS font-size"),
    (re.compile(r"(?<![\w-])padding\s*:\s*\d"), "a literal CSS padding"),
    (re.compile(r"border-radius\s*:\s*\d"), "a literal CSS border-radius"),
    (re.compile(r"max-width\s*:\s*\d"), "a literal CSS max-width"),
    (re.compile(r"(?:color|background)\s*:\s*#[0-9A-Fa-f]{3,8}"), "a literal CSS colour"),
    (re.compile(r"set_font\([^)]*,\s*[\d.]+\)"), "a literal PDF font size"),
    (re.compile(r"auto=True, margin=\d"), "a literal PDF margin"),
]


def test_templates_read_the_design_tokens() -> None:
    problems = []
    for name in FILES:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "design_tokens" in text, f"{name} does not import the design tokens"
        for n, line in enumerate(text.splitlines(), 1):
            for pattern, what in RAW:
                if pattern.search(line):
                    problems.append(f"{name}:{n}: {what}: {line.strip()[:90]}")
    assert not problems, "\n".join(problems)


def test_tokens_file_has_what_the_templates_use() -> None:
    from shared import design_tokens as T

    assert T.EMAIL["size"]["body"] == 16 and T.EMAIL["lineHeight"] == 1.5
    assert T.PDF["size"]["total"] == 12
    assert T.COLOR["peacock"] == "#0B5D66"
