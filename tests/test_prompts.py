import pytest

from forgeai.prompts import PromptError, all_prompt_names, load_prompt, parse_prompt


def test_every_prompt_file_has_header_and_parses() -> None:
    names = all_prompt_names()
    assert names
    for n in names:
        p = load_prompt(n)
        assert p.header["prompt"] == n, f"{n}: header 'prompt' must equal its path"
        assert p.header["purpose"] and p.header["output_schema"]


def test_missing_variable_raises() -> None:
    p = parse_prompt("x", "<!--\nprompt: x\nversion: 1\npurpose: p\ninputs: a\noutput_schema: s\n-->\n## user\n{{a}} {{b}}")
    with pytest.raises(PromptError):
        p.render(a=1)
    assert p.render(a=1, b='{"json": true}')[0]["content"] == '1 {"json": true}'
