"""Atomic Swaps — HTLC-based trustless cross-chain exchange."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from decimal import Decimal
from enum import Enum
import hashlib, secrets, time

class SwapState(Enum):
    INITIATED = "initiated"
    LOCKED_A = "locked_a"
    LOCKED_B = "locked_b"
    REDEEMED = "redeemed"
    REFUNDED = "refunded"
    EXPIRED = "expired"

@dataclass
class SwapSecret:
    secret: bytes
    hash_lock: bytes
    created_at: float = field(default_factory=time.time)

    @classmethod
    def generate(cls) -> "SwapSecret":
        s = secrets.token_bytes(32)
        return cls(secret=s, hash_lock=hashlib.sha256(s).digest())

    def verify(self, candidate: bytes) -> bool:
        return hashlib.sha256(candidate).digest() == self.hash_lock

@dataclass
class HTLC:
    htlc_id: str
    swap_id: str
    sender: str
    recipient: str
    amount: Decimal
    asset: str
    chain: str
    hash_lock: bytes
    timeout: float
    created_at: float = field(default_factory=time.time)
    state: SwapState = SwapState.INITIATED
    redeemed: bool = False
    refunded: bool = False

    @property
    def is_expired(self) -> bool:
        return time.time() > self.timeout

    @property
    def can_redeem(self) -> bool:
        return not self.is_expired and not self.redeemed and not self.refunded

    @property
    def can_refund(self) -> bool:
        return self.is_expired and not self.redeemed and not self.refunded

@dataclass
class AtomicSwap:
    swap_id: str
    party_a: str
    party_b: str
    asset_a: str
    asset_b: str
    amount_a: Decimal
    amount_b: Decimal
    chain_a: str
    chain_b: str
    state: SwapState = SwapState.INITIATED
    htlc_a: Optional[HTLC] = None
    htlc_b: Optional[HTLC] = None
    secret: Optional[SwapSecret] = None
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None

class AtomicSwapEngine:
    """Trustless cross-chain atomic swap engine using HTLCs."""

    DEFAULT_TIMEOUT = 24 * 3600

    def __init__(self):
        self.swaps: Dict[str, AtomicSwap] = {}
        self.htlcs: Dict[str, HTLC] = {}
        self.secrets: Dict[str, SwapSecret] = {}
        self.completed_count = 0

    def initiate_swap(self, party_a: str, party_b: str,
                      asset_a: str, amount_a: Decimal,
                      asset_b: str, amount_b: Decimal,
                      chain_a: str, chain_b: str,
                      timeout_hours: int = 24) -> AtomicSwap:
        swap_id = hashlib.sha256(f"{party_a}:{party_b}:{time.time()}".encode()).hexdigest()[:16]
        secret = SwapSecret.generate()
        now = time.time()

        swap = AtomicSwap(
            swap_id=swap_id, party_a=party_a, party_b=party_b,
            asset_a=asset_a, asset_b=asset_b,
            amount_a=amount_a, amount_b=amount_b,
            chain_a=chain_a, chain_b=chain_b, secret=secret)

        htlc_a = HTLC(
            htlc_id=f"htlc_a_{swap_id}", swap_id=swap_id,
            sender=party_a, recipient=party_b,
            amount=amount_a, asset=asset_a, chain=chain_a,
            hash_lock=secret.hash_lock, timeout=now + timeout_hours * 3600)

        htlc_b = HTLC(
            htlc_id=f"htlc_b_{swap_id}", swap_id=swap_id,
            sender=party_b, recipient=party_a,
            amount=amount_b, asset=asset_b, chain=chain_b,
            hash_lock=secret.hash_lock, timeout=now + (timeout_hours / 2) * 3600)

        swap.htlc_a, swap.htlc_b = htlc_a, htlc_b
        swap.state = SwapState.LOCKED_A
        self.swaps[swap_id] = swap
        self.htlcs[htlc_a.htlc_id] = htlc_a
        self.htlcs[htlc_b.htlc_id] = htlc_b
        self.secrets[swap_id] = secret
        return swap

    def lock_b(self, swap_id: str) -> bool:
        swap = self.swaps.get(swap_id)
        if not swap or swap.state != SwapState.LOCKED_A:
            return False
        swap.state = SwapState.LOCKED_B
        return True

    def redeem_b(self, swap_id: str, secret: bytes) -> bool:
        swap = self.swaps.get(swap_id)
        if not swap or swap.state != SwapState.LOCKED_B:
            return False
        if not swap.secret.verify(secret) or not swap.htlc_b.can_redeem:
            return False
        swap.htlc_b.redeemed = True
        return True

    def complete_swap(self, swap_id: str, secret: bytes) -> bool:
        swap = self.swaps.get(swap_id)
        if not swap or swap.state != SwapState.LOCKED_B:
            return False
        if not swap.secret.verify(secret) or not swap.htlc_a.can_redeem:
            return False
        swap.htlc_a.redeemed = True
        swap.state = SwapState.REDEEMED
        swap.completed_at = time.time()
        self.completed_count += 1
        return True

    def refund(self, swap_id: str) -> bool:
        swap = self.swaps.get(swap_id)
        if not swap:
            return False
        refunded = False
        for h in (swap.htlc_a, swap.htlc_b):
            if h and h.can_refund:
                h.refunded = True
                refunded = True
        if refunded:
            swap.state = SwapState.REFUNDED
        return refunded

    def get_swap(self, swap_id: str) -> Optional[AtomicSwap]:
        return self.swaps.get(swap_id)

    def active_swaps(self) -> List[AtomicSwap]:
        return [s for s in self.swaps.values()
                if s.state in (SwapState.INITIATED, SwapState.LOCKED_A, SwapState.LOCKED_B)]

    def stats(self) -> dict:
        return {
            "total_swaps": len(self.swaps),
            "active": len(self.active_swaps()),
            "completed": self.completed_count,
            "refunded": sum(1 for s in self.swaps.values() if s.state == SwapState.REFUNDED),
            "total_htlcs": len(self.htlcs)}
