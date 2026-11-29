"""Chain Abstraction Layer — Single API for all chains."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from decimal import Decimal
import hashlib, time

@dataclass
class UnifiedAccount:
    did: str
    addresses: Dict[str, str] = field(default_factory=dict)
    balances: Dict[str, Dict[str, Decimal]] = field(default_factory=dict)
    nonces: Dict[str, int] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def total_balance(self, asset: str) -> Decimal:
        total = Decimal("0")
        for chain_balances in self.balances.values():
            total += chain_balances.get(asset, Decimal("0"))
        return total

    def balance_on(self, chain: str, asset: str) -> Decimal:
        return self.balances.get(chain, {}).get(asset, Decimal("0"))

@dataclass
class ChainAdapter:
    chain_name: str
    chain_id: str
    rpc_endpoint: str
    block_time_seconds: float
    finality_blocks: int
    native_asset: str
    supports_account_abstraction: bool = False

    def estimate_finality_time(self) -> float:
        return self.block_time_seconds * self.finality_blocks

class ChainAbstractionLayer:
    """Unified interface across all chains."""

    def __init__(self):
        self.adapters: Dict[str, ChainAdapter] = {}
        self.accounts: Dict[str, UnifiedAccount] = {}
        self._register_default_chains()

    def _register_default_chains(self) -> None:
        chains = [
            ChainAdapter("atlas", "1337", "http://localhost:8000", 6, 1, "ATLAS"),
            ChainAdapter("ethereum", "1", "https://eth.llamarpc.com", 12, 12, "ETH", True),
            ChainAdapter("polygon", "137", "https://polygon-rpc.com", 2, 128, "MATIC", True),
            ChainAdapter("arbitrum", "42161", "https://arb1.arbitrum.io/rpc", 0.25, 1, "ETH", True),
            ChainAdapter("solana", "mainnet-beta", "https://api.mainnet-beta.solana.com", 0.4, 32, "SOL"),
            ChainAdapter("cosmos", "cosmoshub-4", "https://cosmos-rpc.publicnode.com", 6, 1, "ATOM")]
        for c in chains:
            self.adapters[c.chain_name] = c

    def register_chain(self, adapter: ChainAdapter) -> None:
        self.adapters[adapter.chain_name] = adapter

    def get_or_create_account(self, did: str) -> UnifiedAccount:
        if did not in self.accounts:
            account = UnifiedAccount(did=did)
            for chain_name in self.adapters:
                addr_hash = hashlib.sha256(f"{did}:{chain_name}".encode()).hexdigest()
                account.addresses[chain_name] = f"0x{addr_hash[:40]}"
            self.accounts[did] = account
        return self.accounts[did]

    def credit(self, did: str, chain: str, asset: str, amount: Decimal) -> bool:
        if chain not in self.adapters:
            return False
        account = self.get_or_create_account(did)
        account.balances.setdefault(chain, {})
        account.balances[chain][asset] = account.balances[chain].get(asset, Decimal("0")) + amount
        return True

    def debit(self, did: str, chain: str, asset: str, amount: Decimal) -> bool:
        account = self.get_or_create_account(did)
        current = account.balance_on(chain, asset)
        if current < amount:
            return False
        account.balances[chain][asset] = current - amount
        return True

    def unified_balance(self, did: str, asset: str) -> Decimal:
        return self.get_or_create_account(did).total_balance(asset)

    def estimate_gas(self, chain: str, tx_type: str = "transfer") -> dict:
        base_gas = {"transfer": 21000, "swap": 150000, "mint": 80000,
                    "stake": 100000, "vote": 60000}
        adapter = self.adapters.get(chain)
        if not adapter:
            return {"error": "Unknown chain"}
        return {
            "chain": chain, "tx_type": tx_type,
            "gas_units": base_gas.get(tx_type, 100000),
            "native_asset": adapter.native_asset,
            "finality_seconds": adapter.estimate_finality_time(),
            "supports_aa": adapter.supports_account_abstraction}

    def list_chains(self) -> List[dict]:
        return [{"name": a.chain_name, "chain_id": a.chain_id,
                 "block_time": a.block_time_seconds,
                 "finality_seconds": a.estimate_finality_time(),
                 "native_asset": a.native_asset,
                 "aa": a.supports_account_abstraction}
                for a in self.adapters.values()]

    def stats(self) -> dict:
        return {
            "total_chains": len(self.adapters),
            "aa_enabled_chains": sum(1 for a in self.adapters.values() if a.supports_account_abstraction),
            "total_accounts": len(self.accounts),
            "chains": list(self.adapters.keys())}
