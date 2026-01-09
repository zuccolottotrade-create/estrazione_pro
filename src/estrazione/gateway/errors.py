class GatewayError(Exception):
    """Errore generico di gateway."""


class PrecheckError(GatewayError):
    """Errore durante i controlli preliminari (porta/handshake)."""


class IBHistoricalError(GatewayError):
    """Errore durante richiesta dati storici."""


class IBContractError(GatewayError):
    """Errore durante contract details / selezione contratto."""

