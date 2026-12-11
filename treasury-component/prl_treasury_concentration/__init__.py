"""Independent, zero-dependency caller-configured treasury concentration checks."""
from .checker import TreasuryError, analyze

__version__ = "0.1.0"
__all__ = ["TreasuryError", "analyze", "__version__"]
