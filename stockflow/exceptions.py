"""Custom domain exceptions for StockFlow SQL."""


class StockFlowError(Exception):
    """Base exception for application-level errors."""


class ValidationError(StockFlowError):
    """Raised when input data fails business validation."""


class EntityNotFoundError(StockFlowError):
    """Raised when a requested database record does not exist."""


class DuplicateEntityError(StockFlowError):
    """Raised when inserting a record violates a UNIQUE constraint."""


class InsufficientStockError(StockFlowError):
    """Raised when an order requests more units than available in inventory."""
