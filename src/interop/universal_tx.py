"""Universal Transaction Format — Chain-agnostic transaction schema."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from decimal import Decimal
from enum import Enum
import hashlib, time, json

class ChainFamily(Enum):
    EVM = "evm"
    SOLANA = "solana"
    COSMOS = "cosmos"
    ATLAS = "atlas"

class TxStatus(Enum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    CONFIRMING = "confirming"
    FINALIZED = "finalized"
    FAILED = "failed"

@dataclass
class UniversalTransaction:
    utf_id: str
    chain_family: ChainFamily
    chain_id: str
    sender: str
    recipient: str
    amount: Decimal
    asset: str
    data: bytes = b""
    gas_limit: Optional[int] = None
    gas_price: Optional[Decimal] = None
    nonce: Optional[int] = None
    status: TxStatus = TxStatus.PENDING
    native_tx_hash: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    submitted_at: Optional[float] = None
    finalized_at: Optional[float] = None

class TransactionEncoder:
    """Encodes universal transactions to native chain formats."""

    def encode_evm(self, tx: UniversalTransaction) -> dict:
        return {
            "to": tx.recipient, "from": tx.sender,
            "value": hex(int(tx.amount * Decimal("1e18"))),
            "data": "0x" + tx.data.hex() if tx.data else "0x",
            "gas": hex(tx.gas_limit or 21000),
            "gasPrice": hex(int((tx.gas_price or Decimal("1")) * Decimal("1e9"))),
            "nonce": hex(tx.nonce or 0),
            "chainId": int(tx.chain_id) if tx.chain_id.isdigit() else tx.chain_id}

    def encode_solana(self, tx: UniversalTransaction) -> dict:
        return {
            "feePayer": tx.sender,
            "recentBlockhash": hashlib.sha256(tx.utf_id.encode()).hexdigest()[:32],
            "instructions": [{
                "programId": tx.recipient,
                "accounts": [tx.sender, tx.recipient],
                "data": tx.data.hex() if tx.data else "",
                "lamports": int(tx.amount * Decimal("1e9"))}]}

    def encode_cosmos(self, tx: UniversalTransaction) -> dict:
        return {
            "body": {
                "messages": [{
                    "@type": "/cosmos.bank.v1beta1.MsgSend",
                    "from_address": tx.sender,
                    "to_address": tx.recipient,
                    "amount": [{"denom": tx.asset.lower(), "amount": str(int(tx.amount))}]}],
                "memo": tx.data.decode("utf-8", errors="ignore") if tx.data else ""},
            "authInfo": {
                "fee": {"amount": [], "gasLimit": str(tx.gas_limit or 200000)},
                "signerInfos": []},
            "chain_id": tx.chain_id}

    def encode(self, tx: UniversalTransaction) -> dict:
        if tx.chain_family == ChainFamily.EVM:
            return self.encode_evm(tx)
        if tx.chain_family == ChainFamily.SOLANA:
            return self.encode_solana(tx)
        if tx.chain_family == ChainFamily.COSMOS:
            return self.encode_cosmos(tx)
        return {"from": tx.sender, "to": tx.recipient,
                "amount": str(tx.amount), "asset": tx.asset,
                "data": tx.data.hex() if tx.data else ""}

class CrossChainTracker:
    """Tracks cross-chain transactions with unified status."""

    def __init__(self):
        self.transactions: Dict[str, UniversalTransaction] = {}
        self.encoder = TransactionEncoder()
        self.nonces: Dict[str, int] = {}

    def create_transaction(self, chain_family: ChainFamily, chain_id: str,
                           sender: str, recipient: str, amount: Decimal,
                           asset: str, data: bytes = b"",
                           gas_limit: Optional[int] = None) -> UniversalTransaction:
        nonce = self.nonces.get(sender, 0)
        self.nonces[sender] = nonce + 1
        tx = UniversalTransaction(
            utf_id=hashlib.sha256(f"utf:{sender}:{time.time()}".encode()).hexdigest()[:16],
            chain_family=chain_family, chain_id=chain_id,
            sender=sender, recipient=recipient,
            amount=amount, asset=asset, data=data,
            gas_limit=gas_limit, nonce=nonce)
        self.transactions[tx.utf_id] = tx
        return tx

    def submit(self, utf_id: str) -> Optional[dict]:
        tx = self.transactions.get(utf_id)
        if not tx or tx.status != TxStatus.PENDING:
            return None
        encoded = self.encoder.encode(tx)
        tx.status = TxStatus.SUBMITTED
        tx.submitted_at = time.time()
        tx.native_tx_hash = "0x" + hashlib.sha256(
            json.dumps(encoded, sort_keys=True, default=str).encode()).hexdigest()
        return encoded

    def update_status(self, utf_id: str, status: TxStatus) -> bool:
        tx = self.transactions.get(utf_id)
        if not tx:
            return False
        tx.status = status
        if status == TxStatus.FINALIZED:
            tx.finalized_at = time.time()
        return True

    def get_transaction(self, utf_id: str) -> Optional[UniversalTransaction]:
        return self.transactions.get(utf_id)

    def pending_transactions(self) -> List[UniversalTransaction]:
        return [t for t in self.transactions.values()
                if t.status in (TxStatus.PENDING, TxStatus.SUBMITTED, TxStatus.CONFIRMING)]

    def stats(self) -> dict:
        by_chain: Dict[str, int] = {}
        for t in self.transactions.values():
            by_chain[t.chain_family.value] = by_chain.get(t.chain_family.value, 0) + 1
        return {
            "total_transactions": len(self.transactions),
            "pending": len(self.pending_transactions()),
            "finalized": sum(1 for t in self.transactions.values() if t.status == TxStatus.FINALIZED),
            "failed": sum(1 for t in self.transactions.values() if t.status == TxStatus.FAILED),
            "by_chain": by_chain}
