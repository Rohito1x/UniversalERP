"""E-signature provider integration foundation.

Never claims that an uploaded image of a signature is a legally binding digital
signature or compliant with Nepal's Electronic Transactions Act without a
verified external cryptographic signing provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SignatureDispatchResult:
    status: str  # "provider_unconfigured" | "requested" | "failed"
    provider_name: str
    detail: str


class ESignatureProviderAdapter(Protocol):
    def request_signature(
        self, *, document_sha256: str, signer_email: str, title: str
    ) -> SignatureDispatchResult: ...


class UnconfiguredESignatureAdapter:
    def request_signature(
        self, *, document_sha256: str, signer_email: str, title: str
    ) -> SignatureDispatchResult:
        return SignatureDispatchResult(
            status="provider_unconfigured",
            provider_name="none",
            detail=(
                "No legally verified e-signature provider configured. "
                "Request recorded with SHA-256 document hash only."
            ),
        )
