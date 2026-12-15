"""GraphQA - a graph-based QA agent. The version lives in pyproject.toml only."""
try:
    from importlib.metadata import PackageNotFoundError, version
    __version__ = version("graphqa")
except PackageNotFoundError:          # running from a source checkout that is not installed
    __version__ = "0.0.0+source"
