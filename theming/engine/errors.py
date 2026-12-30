class ThemeError(Exception):
    """An expected failure, reported to the user without a traceback."""


class ConfigError(ThemeError):
    """A preset, settings file or adapter manifest is invalid."""


class RenderError(ThemeError):
    """A template could not be rendered."""


class DependencyError(ThemeError):
    """A required program or package is not available."""


class ConflictError(ThemeError):
    """Applying would replace something the engine does not own."""
