# Contributing

Thanks for helping out!

1. Fork the repo and create a branch.
2. Install for development: `pip install -e ".[dev]"`
3. Make your change and add a test if you can.
4. Run `ruff check .` and `pytest`.
5. Open a pull request describing what and why.

## Adding a new tool
- Use the `@tool` decorator and write a clear docstring (the model reads it).
- Add lazy imports for heavy libraries and list them under an extra in `pyproject.toml`.
- Anything that changes the outside world must call `_approve(...)` first.
- Add the tool to the right toolkit list at the bottom of `extra.py`.