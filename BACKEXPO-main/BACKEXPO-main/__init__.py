try:  # imported as a package
    from .main import app, build_weekly_plan  # noqa: F401
except ImportError:  # collected as a plain directory (pytest, scripts)
    pass
