"""CV Parser: extrage informatii dintr-un CV (pdf, docx, html, txt) cu expresii regulate."""

from .extractor import CVData, Result, parse_file, parse_text

__all__ = ["CVData", "Result", "parse_file", "parse_text"]
__version__ = "1.0.0"
