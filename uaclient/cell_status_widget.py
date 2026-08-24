"""셀 상태 대시보드 — rx_opcua_adapter(rx-opcua-aggregator)가 노출하는
RX Cell01 노드(namespace 1)를 구독해 배지로 보여준다.

rx_poc의 rx_opcua_adapter/include/rx/opcua_adapter/node_ids.hpp에 정의된
NODE_IDENTITIES와 정확히 같은 numeric id를 그대로 쓴다 — 그쪽 노드 구성이
바뀌면 여기 _FIELDS도 같이 갱신해야 한다.

기존 OPC UA 연결(uaclient.py의 UaClient)을 그대로 재사용하며, 이 위젯을 위한
별도 연결은 만들지 않는다 — rx-opcua-aggregator도 결국 opc.tcp 서버 하나일
뿐이라, 사용자가 평소처럼 "Connect"만 하면 이 도크도 같이 채워진다. 대상
노드가 없는 일반 OPC UA 서버에 붙었을 때는 조용히 빈 배지로 남는다(에러로
취급하지 않는다).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QFormLayout, QLabel, QWidget

from asyncua import ua
from asyncua.sync import SyncNode

from uaclient.uaclient import UaClient

if TYPE_CHECKING:
    from uaclient.mainwindow import Window

LOGGER = logging.getLogger(__name__)

_NAMESPACE_INDEX = 1

# (표시 라벨, numeric id) — node_ids.hpp의 NODE_IDENTITIES와 대응.
_FIELDS: list[tuple[str, int]] = [
    ("Health", 1201),
    ("Task", 1401),
    ("Runtime seq", 1301),
    ("Operation state", 1601),
    ("Operation id", 1602),
    ("Invocations", 1603),
    ("Effects", 1604),
    ("Alarms", 1701),
    ("Evidence mode", 1801),
]

# RX UI-S0(feature-rx-os의 ui/src/tokens.ts) 다크 Control Deck 팔레트에서
# 가져온 상태색.
_COLOR_OK = "#3fbfaf"
_COLOR_WARN = "#d9a13b"
_COLOR_BAD = "#e06055"
_COLOR_MUTED = "#93a39c"

_BAD_VALUES = {"FAULT", "FAILED", "OFFLINE", "REJECTED", "UNKNOWN"}
_WARN_VALUES = {"DEGRADED", "RECOVERY_REQUIRED", "OUTCOME_UNKNOWN"}


class _CellStatusHandler(QObject):
    changed = pyqtSignal(int, object)  # (numeric id, value)

    def datachange_notification(self, node: SyncNode, val: Any, data: Any) -> None:
        self.changed.emit(node.nodeid.Identifier, val)


class CellStatusUI(QWidget):
    def __init__(self, window: "Window", uaclient: UaClient) -> None:
        super().__init__(window)
        self._window = window
        self.uaclient = uaclient
        self._handler = _CellStatusHandler()
        self._value_labels: dict[int, QLabel] = {}
        self._subscribed: list[SyncNode] = []

        layout = QFormLayout(self)
        for label, numeric_id in _FIELDS:
            value_label = QLabel("—", self)
            value_label.setStyleSheet(f"color: {_COLOR_MUTED};")
            self._value_labels[numeric_id] = value_label
            layout.addRow(f"{label}:", value_label)

        self._handler.changed.connect(
            self._on_value_changed, type=Qt.ConnectionType.QueuedConnection  # type: ignore[call-arg]
        )

    def on_connected(self) -> None:
        """Window.connect() 성공 직후 호출 — 대상 노드가 있으면 구독한다."""
        for _label, numeric_id in _FIELDS:
            try:
                node = self.uaclient.get_node(ua.NodeId(numeric_id, _NAMESPACE_INDEX))
                node.read_data_value()  # 존재하지 않으면 여기서 예외가 난다
                self.uaclient.subscribe_datachange(node, self._handler)
                self._subscribed.append(node)
            except Exception:
                # rx-opcua-aggregator가 아닌 일반 OPC UA 서버에 붙은 경우 —
                # 조용히 빈 배지로 둔다. 실제 rx 서버인데도 실패하면 로그로 확인.
                LOGGER.debug("셀 상태 노드 없음 (id=%s) — 대상 서버가 아닐 수 있음", numeric_id)

    def clear(self) -> None:
        for node in self._subscribed:
            try:
                self.uaclient.unsubscribe_datachange(node)
            except Exception:
                pass
        self._subscribed = []
        for value_label in self._value_labels.values():
            value_label.setText("—")
            value_label.setStyleSheet(f"color: {_COLOR_MUTED};")

    def _on_value_changed(self, numeric_id: int, value: Any) -> None:
        label = self._value_labels.get(numeric_id)
        if label is None:
            return
        text = str(value)
        label.setText(text)
        label.setStyleSheet(f"color: {self._color_for(text)};")

    @staticmethod
    def _color_for(text: str) -> str:
        upper = text.upper()
        if upper in _BAD_VALUES:
            return _COLOR_BAD
        if upper in _WARN_VALUES:
            return _COLOR_WARN
        return _COLOR_OK
