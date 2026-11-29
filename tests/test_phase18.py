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

def test_atomic_swap():
    engine = AtomicSwapEngine()
    swap = engine.initiate_swap(
        party_a="did:atlas:alice", party_b="did:atlas:bob",
        asset_a="ATLAS", amount_a=Decimal("1000"),
        asset_b="ETH", amount_b=Decimal("0.5"),
        chain_a="atlas", chain_b="ethereum",
        timeout_hours=24,
    )
    assert swap.state == SwapState.LOCKED_A
    assert swap.htlc_a is not None
    assert swap.htlc_b is not None
    assert swap.htlc_a.amount == Decimal("1000")
    assert swap.htlc_b.amount == Decimal("0.5")
    # HTLC A timeout should be longer than HTLC B
    assert swap.htlc_a.timeout > swap.htlc_b.timeout

    # B locks their side
    assert engine.lock_b(swap.swap_id) is True
    assert swap.state == SwapState.LOCKED_B

    # A redeems with secret
    secret = engine.secrets[swap.swap_id].secret
    assert engine.redeem_b(swap.swap_id, secret) is True
    assert swap.htlc_b.redeemed is True

    # B completes swap
    assert engine.complete_swap(swap.swap_id, secret) is True
    assert swap.state == SwapState.REDEEMED
    assert engine.completed_count == 1

    stats = engine.stats()
    assert stats["completed"] == 1

def test_atomic_swap_wrong_secret():
    engine = AtomicSwapEngine()
    swap = engine.initiate_swap(
        "did:atlas:alice", "did:atlas:bob",
        "ATLAS", Decimal("100"), "ETH", Decimal("0.1"),
        "atlas", "ethereum")
    engine.lock_b(swap.swap_id)
    # Wrong secret should fail
    assert engine.redeem_b(swap.swap_id, b"wrong_secret_32_bytes_long_padding") is False

def test_ibc_relayer():
    relayer = IBCRelayer()
    channel = relayer.create_channel(
        channel_id="channel-0", port_id="transfer",
        counterparty_channel="channel-5", counterparty_port="transfer",
        connection_id="connection-0", order=ChannelOrder.UNORDERED)
    assert channel.state == ChannelState.OPEN

    # Send packet
    packet = relayer.send_packet("channel-0", "channel-5", b"atlas_value_data", timeout_seconds=600)
    assert packet.sequence == 1
    assert packet.state == PacketState.SENT

    # Receive
    assert relayer.receive_packet(packet.packet_id) is True
    assert packet.state == PacketState.RECEIVED
    assert channel.packets_received == 1

    # Acknowledge
    assert relayer.acknowledge_packet(packet.packet_id) is True
    assert packet.state == PacketState.ACKNOWLEDGED

    # Light client
    relayer.update_light_client("cosmoshub-4", 1000000, b"header_data")
    assert "cosmoshub-4" in relayer.light_clients

    stats = relayer.stats()
    assert stats["open_channels"] == 1
    assert stats["relay_stats"]["packets_relayed"] == 1

def test_ibc_timeout():
    relayer = IBCRelayer()
    relayer.create_channel("channel-1", "transfer", "channel-2", "transfer", "conn-1")
    packet = relayer.send_packet("channel-1", "channel-2", b"data", timeout_seconds=0)
    time.sleep(0.01)
    assert packet.is_expired is True
    received = relayer.receive_packet(packet.packet_id)
    assert received is False
    assert packet.state == PacketState.TIMEOUT

def test_bridge_aggregator():
    agg = BridgeAggregator()
    # Register bridges
    agg.register_bridge("wormhole", security_score=0.95, liquidity_usd=Decimal("10000000"))
    agg.register_bridge("axelar", security_score=0.85, liquidity_usd=Decimal("5000000"))
    agg.register_bridge("atlas-native", security_score=0.99, liquidity_usd=Decimal("20000000"))

    # Register routes
    agg.register_route("wormhole", "atlas", "ethereum", "ATLAS", fee_bps=10, estimated_seconds=180)
    agg.register_route("axelar", "atlas", "ethereum", "ATLAS", fee_bps=5, estimated_seconds=300)
    agg.register_route("atlas-native", "atlas", "ethereum", "ATLAS", fee_bps=8, estimated_seconds=120)

    # Quote
    quote = agg.quote("atlas", "ethereum", "ATLAS", Decimal("1000"))
    assert quote is not None
    assert quote.best_route.asset == "ATLAS"
    assert quote.fee_amount > 0
    assert len(quote.alternatives) >= 1

    # Execute
    record = agg.execute(quote.quote_id, "did:atlas:alice", "did:atlas:bob")
    assert record is not None
    assert record["status"] == "pending"

    # Failure handling
    agg.report_failure("wormhole")
    assert agg.bridges["wormhole"].status == RouteStatus.DEGRADED
    agg.report_failure("wormhole")
    agg.report_failure("wormhole")
    assert agg.bridges["wormhole"].status == RouteStatus.OFFLINE

    # Heal
    agg.heal_bridge("wormhole")
    assert agg.bridges["wormhole"].status == RouteStatus.HEALTHY

    stats = agg.stats()
    assert stats["total_bridges"] == 3
    assert stats["total_routes"] == 3

def test_transaction_encoder():
    encoder = TransactionEncoder()
    from src.interop.universal_tx import UniversalTransaction
    tx = UniversalTransaction(
        utf_id="test_tx_1", chain_family=ChainFamily.EVM, chain_id="1",
        sender="0xSender", recipient="0xRecipient",
        amount=Decimal("1.5"), asset="ETH", gas_limit=21000)
    evm_encoded = encoder.encode_evm(tx)
    assert "to" in evm_encoded
    assert evm_encoded["to"] == "0xRecipient"

    # Solana
    tx.chain_family = ChainFamily.SOLANA
    sol_encoded = encoder.encode_solana(tx)
    assert "feePayer" in sol_encoded
    assert sol_encoded["feePayer"] == "0xSender"

    # Cosmos
    tx.chain_family = ChainFamily.COSMOS
    cosmos_encoded = encoder.encode_cosmos(tx)
    assert "body" in cosmos_encoded
    assert cosmos_encoded["body"]["messages"][0]["from_address"] == "0xSender"

def test_cross_chain_tracker():
    tracker = CrossChainTracker()
    tx = tracker.create_transaction(
        ChainFamily.EVM, "1", "0xAlice", "0xBob",
        Decimal("100"), "USDC")
    assert tx.nonce == 0
    assert tx.status == TxStatus.PENDING

    # Submit
    encoded = tracker.submit(tx.utf_id)
    assert encoded is not None
    assert tx.status == TxStatus.SUBMITTED
    assert tx.native_tx_hash is not None

    # Finalize
    assert tracker.update_status(tx.utf_id, TxStatus.FINALIZED) is True
    assert tx.finalized_at is not None

    # Second tx should have nonce 1
    tx2 = tracker.create_transaction(
        ChainFamily.EVM, "1", "0xAlice", "0xBob", Decimal("50"), "USDC")
    assert tx2.nonce == 1

    stats = tracker.stats()
    assert stats["total_transactions"] == 2
    assert stats["finalized"] == 1

def test_chain_abstraction():
    cal = ChainAbstractionLayer()
    assert len(cal.adapters) >= 6

    chains = cal.list_chains()
    assert len(chains) >= 6
    assert any(c["name"] == "atlas" for c in chains)
    assert any(c["name"] == "ethereum" for c in chains)

    # Unified account
    account = cal.get_or_create_account("did:atlas:alice")
    assert len(account.addresses) >= 6
    assert all(addr.startswith("0x") for addr in account.addresses.values())

    # Credit across chains
    cal.credit("did:atlas:alice", "atlas", "ATLAS", Decimal("1000"))
    cal.credit("did:atlas:alice", "ethereum", "ATLAS", Decimal("500"))

    # Unified balance
    total = cal.unified_balance("did:atlas:alice", "ATLAS")
    assert total == Decimal("1500")

    # Debit
    assert cal.debit("did:atlas:alice", "atlas", "ATLAS", Decimal("200")) is True
    assert cal.unified_balance("did:atlas:alice", "ATLAS") == Decimal("1300")

    # Insufficient balance
    assert cal.debit("did:atlas:alice", "atlas", "ATLAS", Decimal("99999")) is False

    # Gas estimation
    gas = cal.estimate_gas("ethereum", "transfer")
    assert gas["gas_units"] == 21000
    assert gas["native_asset"] == "ETH"
    assert gas["supports_aa"] is True

    stats = cal.stats()
    assert stats["total_chains"] >= 6
    assert stats["aa_enabled_chains"] >= 3

if __name__ == "__main__":
    test_swap_secret()
    test_atomic_swap()
    test_atomic_swap_wrong_secret()
    test_ibc_relayer()
    test_ibc_timeout()
    test_bridge_aggregator()
    test_transaction_encoder()
    test_cross_chain_tracker()
    test_chain_abstraction()
    print("✅ All Phase 18 tests passed")
