"""Typed exceptions raised across pipeline stages.

Code in app/ should raise these rather than raw ValueError/RuntimeError so
the orchestrator can react appropriately.
"""


class ResumeFactoryError(Exception):
    """Base class."""


class CorpusError(ResumeFactoryError):
    """Problem with the corpus content or index."""


class RetrievalError(ResumeFactoryError):
    """Retrieval returned nothing useful or LanceDB is unavailable."""


class GenerationError(ResumeFactoryError):
    """LLM call failed or produced malformed output."""


class FactCheckHardFail(ResumeFactoryError):
    """Prohibited-claim list was hit. Run must abort, not refine."""

    def __init__(self, flags: list[str]) -> None:
        self.flags = flags
        super().__init__(f"Prohibited claims detected: {', '.join(flags)}")


class CompileError(ResumeFactoryError):
    """pdflatex failed or output didn't meet constraints (e.g., page count)."""


class QualityDegraded(ResumeFactoryError):
    """Pipeline completed but the result is below the quality bar.

    This is not raised by stages; the orchestrator wraps a degraded result
    and the API layer returns the artifacts with a quality flag rather than
    a 500. Kept here for symmetry and possible future use.
    """
