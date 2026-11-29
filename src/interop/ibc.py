"""IBC Relayers — Cosmos Inter-Blockchain Communication."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from enum import Enum
import hashlib, time

class ChannelOrder(Enum):
    ORDERED = "ORDERED"
    UNORDERED = "UNORDERED"

class ChannelState(Enum):
    INIT = "init"
    TRYOPEN = "tryopen"
    OPEN = "open"
    CLOSED = "closed"

class PacketState(Enum):
    SENT = "sent"
    RECEIVED = "received"
    ACKNOWLEDGED = "acknowledged"
    TIMEOUT = "timeout"

@dataclass
class IBCChannel:
    """An IBC channel between two chains."""
    channel_id: str
    port_id: str
    counterparty_channel: str
    counterparty_port: str
    connection_id: str
    order: ChannelOrder
    version: str = "atlas-1"
    state: ChannelState = ChannelState.OPEN
    created_at: float = field(default_factory=time.time)
    packets_sent: int = 0
    packets_received: int = 0

@dataclass
class IBCPacket:
    """An IBC packet transmitted across a channel."""
    packet_id: str
    sequence: int
    source_channel: str
    dest_channel: str
    data: bytes
    timeout_height: int
    timeout_timestamp: float
    state: PacketState = PacketState.SENT
    sent_at: float = field(default_factory=time.time)
    acked_at: Optional[float] = None

    @property
    def is_expired(self) -> bool:
        return time.time() > self.timeout_timestamp

class IBCRelayer:
    """
    IBC relayer for Cosmos ecosystem interop.
    
    Responsibilities:
    - Relay packets between chains
    - Submit light client updates
    - Handle acknowledgements and timeouts
    - Manage channel lifecycle
    """

    def __init__(self, relayer_id: str = "atlas-relayer"):
        self.relayer_id = relayer_id
        self.channels: Dict[str, IBCChannel] = {}
        self.packets: Dict[str, IBCPacket] = {}
        self.light_clients: Dict[str, dict] = {}
        self.sequence_counters: Dict[str, int] = {}
        self.relay_stats = {"packets_relayed": 0, "acks_relayed": 0, "timeouts_processed": 0}

    def create_channel(self, channel_id: str, port_id: str,
                       counterparty_channel: str, counterparty_port: str,
                       connection_id: str,
                       order: ChannelOrder = ChannelOrder.UNORDERED) -> IBCChannel:
        """Create a new IBC channel."""
        channel = IBCChannel(
            channel_id=channel_id, port_id=port_id,
            counterparty_channel=counterparty_channel,
            counterparty_port=counterparty_port,
            connection_id=connection_id,
            order=order,
        )
        self.channels[channel_id] = channel
        self.sequence_counters[f"{port_id}/{channel_id}"] = 0
        return channel

    def close_channel(self, channel_id: str) -> bool:
        channel = self.channels.get(channel_id)
        if channel:
            channel.state = ChannelState.CLOSED
            return True
        return False

    def send_packet(self, source_channel: str, dest_channel: str,
                   data: bytes, timeout_seconds: int = 600) -> IBCPacket:
        """Send a packet over an IBC channel."""
        channel = self.channels.get(source_channel)
        if not channel or channel.state != ChannelState.OPEN:
            raise ValueError(f"Channel {source_channel} not open")

        key = f"{channel.port_id}/{source_channel}"
        self.sequence_counters[key] = self.sequence_counters.get(key, 0) + 1
        seq = self.sequence_counters[key]

        packet = IBCPacket(
            packet_id=hashlib.sha256(f"{source_channel}:{seq}:{time.time()}".encode()).hexdigest()[:16],
            sequence=seq,
            source_channel=source_channel,
            dest_channel=dest_channel,
            data=data,
            timeout_height=0,
            timeout_timestamp=time.time() + timeout_seconds,
        )
        self.packets[packet.packet_id] = packet
        channel.packets_sent += 1
        return packet

    def receive_packet(self, packet_id: str) -> bool:
        """Receive a packet on the destination chain."""
        packet = self.packets.get(packet_id)
        if not packet or packet.state != PacketState.SENT:
            return False
        if packet.is_expired:
            packet.state = PacketState.TIMEOUT
            return False
        packet.state = PacketState.RECEIVED
        dest = self.channels.get(packet.dest_channel)
        if dest:
            dest.packets_received += 1
        return True

    def acknowledge_packet(self, packet_id: str, acknowledgement: bytes = b"OK") -> bool:
        """Relay an acknowledgement back to the source chain."""
        packet = self.packets.get(packet_id)
        if not packet or packet.state != PacketState.RECEIVED:
            return False
        packet.state = PacketState.ACKNOWLEDGED
        packet.acked_at = time.time()
        self.relay_stats["packets_relayed"] += 1
        self.relay_stats["acks_relayed"] += 1
        return True

    def process_timeouts(self) -> int:
        """Process expired packets."""
        count = 0
        for packet in self.packets.values():
            if packet.state == PacketState.SENT and packet.is_expired:
                packet.state = PacketState.TIMEOUT
                count += 1
        self.relay_stats["timeouts_processed"] += count
        return count

    def update_light_client(self, chain_id: str, height: int, header: bytes) -> None:
        """Submit a light client update."""
        self.light_clients[chain_id] = {
            "height": height,
            "header_hash": hashlib.sha256(header).hexdigest()[:16],
            "updated_at": time.time(),
        }

    def open_channels(self) -> List[IBCChannel]:
        return [c for c in self.channels.values() if c.state == ChannelState.OPEN]

    def stats(self) -> dict:
        return {
            "relayer_id": self.relayer_id,
            "total_channels": len(self.channels),
            "open_channels": len(self.open_channels()),
            "total_packets": len(self.packets),
            "light_clients": len(self.light_clients),
            "relay_stats": dict(self.relay_stats),
        }
