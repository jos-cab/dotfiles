"""Template rendering. The only module that needs Jinja2."""
from .color import FILTERS
from .errors import DependencyError, RenderError


class JinjaRenderer:
    def __init__(self):
        try:
            import jinja2
        except ModuleNotFoundError:
            raise DependencyError(
                "Jinja2 is not available for this Python (Arch package: python-jinja)") from None
        self._jinja = jinja2

    def render(self, text, context, filters, where):
        env = self._jinja.Environment(undefined=self._jinja.StrictUndefined, autoescape=False,
                                      keep_trailing_newline=True, trim_blocks=True,
                                      lstrip_blocks=True)
        env.filters.update(FILTERS)
        env.filters.update(filters)
        try:
            return env.from_string(text).render(context)
        except self._jinja.TemplateSyntaxError as error:
            raise RenderError(f"{where}:{error.lineno}: {error.message}") from None
        except Exception as error:  # adapter filters may raise anything
            raise RenderError(f"{where}: {error or type(error).__name__}") from None
