"""玩家列表（Player Info Update）解析与 ping 快照的单元测试。"""

from __future__ import annotations

import unittest
import uuid

from mcbot import versions
from mcbot.client import McBotClient
from mcbot.datatypes import (
    PacketBuffer,
    write_bool,
    write_long,
    write_string,
    write_uuid,
    write_varint,
)


def _entry(player_uuid: uuid.UUID, actions: int, *,
           name: str = "Steve", ping: int = 42, listed: bool = True) -> bytes:
    """按 action 位图顺序拼出一条 Player Info Update 条目。"""
    data = write_uuid(player_uuid)
    if actions & 0x01:
        data += write_string(name) + write_varint(0)
    if actions & 0x02:
        data += write_bool(False)
    if actions & 0x04:
        data += write_varint(0)
    if actions & 0x08:
        data += write_bool(listed)
    if actions & 0x10:
        data += write_varint(ping)
    if actions & 0x20:
        data += write_bool(False)
    return data


def _packet(actions: int, entries: list[bytes]) -> PacketBuffer:
    data = bytes([actions]) + write_varint(len(entries)) + b"".join(entries)
    return PacketBuffer(data)


class PlayerInfoTest(unittest.TestCase):
    def setUp(self):
        self.client = McBotClient("localhost")
        self.client.protocol = 769

    def test_add_then_latency_update(self):
        player = uuid.uuid4()
        self.client._handle_player_info(
            _packet(0x01 | 0x08, [_entry(player, 0x01 | 0x08, name="Alice")]))
        self.assertEqual(self.client.get_player_pings(),
                         [{"name": "Alice", "ping": None}])
        self.client._handle_player_info(
            _packet(0x10, [_entry(player, 0x10, ping=37)]))
        self.assertEqual(self.client.get_player_pings(),
                         [{"name": "Alice", "ping": 37}])

    def test_all_actions_alignment_for_1_21_4(self):
        """0xFF 全位图：字段顺序必须与协议一致，否则名字/延迟会读错。"""
        player = uuid.uuid4()
        entry = (
            write_uuid(player)
            + write_string("Steve") + write_varint(1)
            + write_string("textures") + write_string("val")
            + write_bool(True) + write_string("sig")
            + write_bool(True) + write_uuid(player) + write_long(123)
            + write_varint(3) + b"abc" + write_varint(2) + b"de"
            + write_varint(1)          # 游戏模式
            + write_bool(True)         # 列表可见
            + write_varint(55)         # 延迟
            + write_bool(True) + write_string('"Display"')
            + write_varint(5)          # 列表排序（1.21.2+）
            + write_bool(True)         # 帽子显示（1.21.4）
        )
        self.client._handle_player_info(_packet(0xFF, [entry]))
        self.assertEqual(self.client.get_player_pings(),
                         [{"name": "Steve", "ping": 55}])

    def test_unlisted_and_removed_players_are_excluded(self):
        alice, bob = uuid.uuid4(), uuid.uuid4()
        self.client._handle_player_info(_packet(0x01 | 0x08 | 0x10, [
            _entry(alice, 0x01 | 0x08 | 0x10, name="Alice", ping=20),
            _entry(bob, 0x01 | 0x08 | 0x10, name="Bob", ping=80),
        ]))
        self.client._handle_player_info(_packet(0x08, [
            _entry(bob, 0x08, listed=False)]))
        self.assertEqual(self.client.get_player_pings(),
                         [{"name": "Alice", "ping": 20}])
        self.client._handle_player_info_remove(
            PacketBuffer(write_varint(1) + write_uuid(alice)))
        self.assertEqual(self.client.get_player_pings(), [])

    def test_sorted_by_ping_with_unknown_last(self):
        self.client._handle_player_info(_packet(0x01 | 0x08 | 0x10, [
            _entry(uuid.uuid4(), 0x01 | 0x08 | 0x10, name="Bob", ping=90),
            _entry(uuid.uuid4(), 0x01 | 0x08 | 0x10, name="Alice", ping=10),
        ]))
        # Carol 只带“添加 + 列表可见”，没有延迟字段 → ping 为未知
        self.client._handle_player_info(_packet(0x01 | 0x08, [
            _entry(uuid.uuid4(), 0x01 | 0x08, name="Carol")]))
        self.assertEqual(
            [p["name"] for p in self.client.get_player_pings()],
            ["Alice", "Bob", "Carol"])
        self.assertIsNone(self.client.get_player_pings()[2]["ping"])

    def test_packet_ids_exist_for_supported_protocols(self):
        expected = {765: (0x3C, 0x3B), 767: (0x3E, 0x3D), 769: (0x40, 0x3F)}
        for protocol, (info_id, remove_id) in expected.items():
            info = versions.get_version(protocol)
            self.assertIsNotNone(info)
            self.assertEqual(info.in_id("play", "player_info"), info_id)
            self.assertEqual(info.in_id("play", "player_info_remove"),
                             remove_id)


if __name__ == "__main__":
    unittest.main()
