# Packaging & Distribution Guide

`Data Manager` supports standard Python wheel/editable distribution (`pyproject.toml` + `setuptools`) as well as standalone executable packaging via Qt's native `pyside6-deploy`.

## 1. Editable Install & Console Script

```bash
venv/bin/python packaging/build.py --mode editable
```

After installation, launch the application from any working directory:

```bash
venv/bin/data-manager
```

On first run from any directory, `DependencyContainer` initializes:
- SQLite database & schema migrations (`data/datamanager.db` by default, or `DATAMANAGER_DB_PATH`)
- Rotating log file (`logs/datamanager.log` by default, or `DATAMANAGER_LOG_LEVEL`)

## 2. Wheel Distribution

```bash
venv/bin/python packaging/build.py --mode wheel --output-dir dist
```

Install the generated `.whl` into an isolated target virtual environment:

```bash
python -m venv /path/to/target-venv
/path/to/target-venv/bin/pip install dist/data_manager-0.1.0-py3-none-any.whl
/path/to/target-venv/bin/data-manager
```

## 3. Standalone Desktop Binary (`pyside6-deploy`)

```bash
venv/bin/python packaging/build.py --mode pyside6-deploy
```

Use `--dry-run` with any mode to preview the exact build command before execution.
