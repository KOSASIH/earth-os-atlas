"""Phase 18 integration tests."""
from decimal import Decimal
from src.interop.atomic_swap import AtomicSwapEngine, SwapState, SwapSecret
from src.interop.ibc import IBCRelayer, ChannelOrder, ChannelState, PacketState
from src.interop.aggregator import BridgeAggregator, RouteStatus
from src.interop.universal_tx import (UniversalTransaction, TransactionEncoder,
                                       CrossChainTracker, ChainFamily, TxStatus)
from src.interop.chain_abstraction import ChainAbstractionLayer
import time

def test_swap_secret():
    secret = SwapSecret.generate()
    assert len(secret.secret) == 32
    assert len(secret.hash_lock) == 32
    assert secret.verify(secret.secret) is True
    assert secret.verify(b"wrong_secret") is False

def test_atomic_swap_full_flow():
    engine = AtomicSwapEngine()
    swap = engine.initiate_swap(
        party_a="did:atlas:alice", party_b="did:atlas:bob",
        asset_a="ATLAS", amount_a=Decimal("1000"),
        asset_b="ETH", amount_b=Decimal("0.5"),
        chain_a="atlas", chain_b="ethereum", timeout_hours=24)
    assert swap.state == SwapState.LOCKED_A
    assert swap.htlc_a.timeout > swap.htlc_b.timeout
    assert engine.lock_b(swap.swap_id) is True
    assert swap.state == SwapState.LOCKED_B
    s = engine.secrets[swap.swap_id].secret
    assert engine.redeem_b(swap.swap_id, s) is True
    assert swap.htlc_b.redeemed is True
    assert engine.complete_swap(swap.swap_id, s) is True
    assert swap.state == SwapState.REDEEMED
    assert engine.stats()["completed"] == 1

def test_atomic_swap_wrong_secret():
    engine = AtomicSwapEngine()
    swap = engine.initiate_swap(
        "did:atlas:alice", "did:atlas:bob",
        "ATLAS", Decimal("100"), "ETH", Decimal("0.1"),
        "atlas", "ethereum")
    engine.lock_b(swap.swap_id)
    assert engine.redeem_b(swap.swap_id, b"wrong_secret_32_bytes_long_padding") is False
    assert swap.state == SwapState.LOCKED_B

def test_ibc_relay_flow():
    relayer = IBCRelayer()
    ch = relayer.create_channel(
        "channel-0", "transfer", "channel-5", "transfer",
        "connection-0", ChannelOrder.UNORDERED)
    assert ch.state == ChannelState.OPEN
    pkt = relayer.send_packet("channel-0", "channel-5", b"atlas_value_data", 600)
    assert pkt.sequence == 1
    assert pkt.state == PacketState.SENT
    assert relayer.receive_packet(pkt.packet_id) is True
    assert pkt.state == PacketState.RECEIVED
    assert ch.packets_received == 1
    assert relayer.acknowledge_packet(pkt.packet_id) is True
    assert pkt.state == PacketState.ACKNOWLEDGED
    relayer.update_light_client("cosmoshub-4", 1000000, b"header_data")
    stats = relayer.stats()
    assert stats["open_channels"] == 1
    assert stats["relay_stats"]["packets_relayed"] == 1

def test_ibc_timeout_handling():
    relayer = IBCRelayer()
    relayer.create_channel("channel-1", "transfer", "channel-2", "transfer", "conn-1")
    pkt = relayer.send_packet("channel-1", "channel-2", b"data", 0)
    time.sleep(0.01)
    assert pkt.is_expired is True
    assert relayer.receive_packet(pkt.packet_id) is False
    assert pkt.state == PacketState.TIMEOUT

def test_bridge_aggregation():
    agg = BridgeAggregator()
    agg.register_bridge("wormhole", 0.95, Decimal("10000000"))
    agg.register_bridge("axelar", 0.85, Decimal("5000000"))
    agg.register_bridge("atlas-native", 0.99, Decimal("20000000"))
    agg.register_route("wormhole", "atlas", "ethereum", "ATLAS", 10, 180)
    agg.register_route("axelar", "atlas", "ethereum", "ATLAS", 5, 300)
    agg.register_route("atlas-native", "atlas", "ethereum", "ATLAS", 8, 120)
    quote = agg.quote("atlas", "ethereum", "ATLAS", Decimal("1000"))
    assert quote is not None
    assert quote.fee_amount > 0
    assert len(quote.alternatives) >= 1
    rec = agg.execute(quote.quote_id, "did:atlas:alice", "did:atlas:bob")
    assert rec["status"] == "pending"
    agg.report_failure("wormhole")
    assert agg.bridges["wormhole"].status == RouteStatus.DEGRADED
    agg.report_failure("wormhole")
    agg.report_failure("wormhole")
    assert agg.bridges["wormhole"].status == RouteStatus.OFFLINE
    agg.heal_bridge("wormhole")
    assert agg.bridges["wormhole"].status == RouteStatus.HEALTHY
    assert agg.stats()["total_bridges"] == 3

def test_transaction_encoders():
    enc = TransactionEncoder()
    tx = UniversalTransaction(
        utf_id="tx1", chain_family=ChainFamily.EVM, chain_id="1",
        sender="0xSender", recipient="0xRecipient",
        amount=Decimal("1.5"), asset="ETH", gas_limit=21000)
    evm = enc.encode_evm(tx)
    assert evm["to"] == "0xRecipient"
    tx.chain_family = ChainFamily.SOLANA
    sol = enc.encode_solana(tx)
    assert sol["feePayer"] == "0xSender"
    tx.chain_family = ChainFamily.COSMOS
    cos = enc.encode_cosmos(tx)
    assert cos["body"]["messages"][0]["from_address"] == "0xSender"

def test_cross_chain_tracker():
    tracker = CrossChainTracker()
    tx = tracker.create_transaction(ChainFamily.EVM, "1", "0xAlice", "0xBob",
                                    Decimal("100"), "USDC")
    assert tx.nonce == 0
    assert tracker.submit(tx.utf_id) is not None
    assert tx.status == TxStatus.SUBMITTED
    assert tracker.update_status(tx.utf_id, TxStatus.FINALIZED) is True
    assert tx.finalized_at is not None
    tx2 = tracker.create_transaction(ChainFamily.EVM, "1", "0xAlice", "0xBob",
                                     Decimal("50"), "USDC")
    assert tx2.nonce == 1
    assert tracker.stats()["finalized"] == 1

def test_chain_abstraction():
    cal = ChainAbstractionLayer()
    assert len(cal.adapters) >= 6
    chains = cal.list_chains()
    assert any(c["name"] == "atlas" for c in chains)
    account = cal.get_or_create_account("did:atlas:alice")
    assert len(account.addresses) >= 6
    cal.credit("did:atlas:alice", "atlas", "ATLAS", Decimal("1000"))
    cal.credit("did:atlas:alice", "ethereum", "ATLAS", Decimal("500"))
    assert cal.unified_balance("did:atlas:alice", "ATLAS") == Decimal("1500")
    assert cal.debit("did:atlas:alice", "atlas", "ATLAS", Decimal("200")) is True
    assert cal.unified_balance("did:atlas:alice", "ATLAS") == Decimal("1300")
    assert cal.debit("did:atlas:alice", "atlas", "ATLAS", Decimal("99999")) is False
    gas = cal.estimate_gas("ethereum", "transfer")
    assert gas["gas_units"] == 21000
    assert gas["supports_aa"] is True

if __name__ == "__main__":
    test_swap_secret()
    test_atomic_swap_full_flow()
    test_atomic_swap_wrong_secret()
    test_ibc_relay_flow()
    test_ibc_timeout_handling()
    test_bridge_aggregation()
    test_transaction_encoders()
    test_cross_chain_tracker()
    test_chain_abstraction()
    print("All Phase 18 tests passed")
